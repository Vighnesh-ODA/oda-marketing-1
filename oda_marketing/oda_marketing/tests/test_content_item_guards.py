# Copyright (c) 2026, Optimum Data Analytics and contributors
# For license information, please see license.txt

import os
from datetime import datetime
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from oda_marketing.oda_marketing.doctype.content_item.content_item import (
	download_content_item_template,
	import_content_items_from_excel,
	send_overdue_sla_notifications,
)
from oda_marketing.oda_marketing.file_security import resolve_site_file
from oda_marketing.oda_marketing.tests.test_ai_agent import (
	TestAIAgentEngine as _Fixtures,
	_create_test_item,
	_set_workflow_state,
)
from oda_marketing.patches.v1_4.retire_editable_prompts import execute as retire_prompts
from oda_marketing.permissions import has_content_item_permission
from oda_marketing.tests.test_demo_script import TEST_LEAD, TEST_LEAD_2, TEST_REVIEWER, TEST_WRITER

_setup, _teardown = _Fixtures.setUp, _Fixtures.tearDown
del _Fixtures

AI_FIELDS = (
	"ai_score", "writer_copilot_feedback", "reviewer_copilot_feedback", "ai_copilot_feedback",
	"ai_generated_prompt", "ai_review_job_token", "reviewer_copilot_instructions",
)


class GuardTestCase(IntegrationTestCase):
	setUp = _setup
	tearDown = _teardown

	def item(self, state="In Progress", **overrides):
		return _set_workflow_state(_create_test_item({"content_file_1": "/files/a.md", **overrides}), state)

	def save_as(self, user, item, **changes):
		frappe.set_user(user)
		try:
			doc = frappe.get_doc("Content Item", item.name)
			doc.update(changes)
			doc.save()
			return doc
		finally:
			frappe.set_user("Administrator")

	def assert_blocked(self, user, item, **changes):
		with self.subTest(user=user, changes=changes), self.assertRaises(frappe.PermissionError):
			self.save_as(user, item, **changes)


class TestFieldGuards(GuardTestCase):
	def test_writer_can_change_the_draft_only_while_drafting(self):
		for state in ("In Progress", "In Revision"):
			item = self.item(state, revision_feedback_notes="Fix section 2")
			self.assertEqual(self.save_as(TEST_WRITER, item, content_file_1="/files/b.md").content_file_1, "/files/b.md")
		for state in ("Briefed", "In Review", "Approved", "Published"):
			item = self.item(state, published_url="https://example.com/post")
			self.assert_blocked(TEST_WRITER, item, content_file_1="/files/b.md")
			self.assert_blocked(TEST_WRITER, item, notes="changed")

	def test_writer_cannot_change_lead_or_reviewer_fields(self):
		item = self.item(risk_flag="At risk", revision_feedback_notes="Original")
		self.assert_blocked(TEST_WRITER, item, published_url="https://example.com/x")
		self.assert_blocked(TEST_WRITER, item, risk_flag="On track")
		self.assert_blocked(TEST_WRITER, item, revision_feedback_notes="Rewritten")
		self.assert_blocked(TEST_WRITER, item, reminder_1_days_before=1)

	def test_reviewer_can_only_write_feedback_in_review(self):
		item = self.item("In Review")
		self.save_as(TEST_REVIEWER, item, revision_feedback_notes="Clarify the intro")
		self.assert_blocked(TEST_REVIEWER, item, content_file_1="/files/b.md")
		self.assert_blocked(TEST_REVIEWER, self.item("In Progress"), revision_feedback_notes="Too early")

	def test_lead_is_not_restricted(self):
		self.save_as(TEST_LEAD_2, self.item("Approved"), content_file_1="/files/b.md", risk_flag="At risk")

	def test_format_publisher_can_set_only_the_live_url(self):
		frappe.db.set_value("Content Item Option", "Blog", "default_publisher", "test-publisher@example.com")
		if not frappe.db.exists("User", "test-publisher@example.com"):
			frappe.get_doc({
				"doctype": "User", "email": "test-publisher@example.com", "first_name": "Publisher",
				"send_welcome_email": 0, "roles": [{"role": "Desk User"}],
			}).insert(ignore_permissions=True)
		item = self.item("Approved")
		self.save_as("test-publisher@example.com", item, published_url="https://example.com/live")
		self.assert_blocked("test-publisher@example.com", item, content_file_1="/files/b.md")

	def test_lead_author_cannot_reassign_and_approve_in_one_save(self):
		item = self.item("In Review", assigned_to=TEST_LEAD)
		self.assert_blocked(TEST_LEAD, item, assigned_to=TEST_WRITER, workflow_state="Approved")
		self.assert_blocked(TEST_LEAD, item, assigned_to=TEST_WRITER)
		self.assert_blocked(TEST_LEAD, item, workflow_state="Approved")

	def test_form_is_told_what_is_editable(self):
		item = self.item("In Progress")
		frappe.set_user(TEST_WRITER)
		item.run_method("onload")
		self.assertEqual(
			item.get_onload("editable_fields"),
			["content_file_1", "content_file_2", "content_file_3", "notes"],
		)


class TestPrivacy(GuardTestCase):
	def test_list_queries_do_not_return_ai_fields_to_non_leads(self):
		item = self.item(assigned_to=TEST_WRITER)
		item.db_set({"reviewer_copilot_feedback": "SECRET", "ai_review_job_token": "SECRET"}, update_modified=False)
		frappe.set_user(TEST_WRITER)
		for fieldname in AI_FIELDS:
			with self.subTest(field=fieldname):
				try:
					rows = frappe.get_list("Content Item", filters={"name": item.name}, fields=["name", fieldname])
				except frappe.PermissionError:
					continue
				self.assertEqual(len(rows), 1)
				self.assertNotIn(fieldname, rows[0])
		frappe.set_user(TEST_LEAD_2)
		rows = frappe.get_list("Content Item", filters={"name": item.name}, fields=["reviewer_copilot_feedback"])
		self.assertEqual(rows[0].reviewer_copilot_feedback, "SECRET")

	def test_form_payload_contains_only_own_reviews(self):
		item = self.item()
		for review_type in ("Writer", "Reviewer"):
			item.append("ai_reviews", {"review_type": review_type, "score": 70, "status": "Revision Required", "feedback": f"{review_type}-FEEDBACK"})
		frappe.flags.in_ai_copilot_review = True
		try:
			item.save(ignore_permissions=True, ignore_version=True)
		finally:
			frappe.flags.in_ai_copilot_review = False

		from frappe.desk.form.load import getdoc

		for user, own, other in ((TEST_WRITER, "Writer", "Reviewer"), (TEST_REVIEWER, "Reviewer", "Writer")):
			frappe.set_user(user)
			frappe.response.docs = []
			getdoc("Content Item", item.name)
			payload = frappe.as_json(frappe.response.docs[0].as_dict())
			self.assertIn(f"{own}-FEEDBACK", payload)
			self.assertNotIn(f"{other}-FEEDBACK", payload)

	def test_writer_save_keeps_the_ai_history(self):
		item = self.item()
		item.append("ai_reviews", {"review_type": "Reviewer", "score": 70, "feedback": "Keep me"})
		frappe.flags.in_ai_copilot_review = True
		try:
			item.save(ignore_permissions=True)
		finally:
			frappe.flags.in_ai_copilot_review = False
		frappe.set_user(TEST_WRITER)
		payload = frappe.get_doc("Content Item", item.name)
		payload.apply_fieldlevel_read_permissions()
		data = payload.as_dict()
		data["notes"] = "Writer edit"
		frappe.get_doc(data).save()
		frappe.set_user("Administrator")
		saved = frappe.get_doc("Content Item", item.name)
		self.assertEqual(saved.notes, "Writer edit")
		self.assertEqual([row.feedback for row in saved.ai_reviews], ["Keep me"])

	def test_default_publisher_is_not_a_lead(self):
		frappe.db.set_single_value("Marketing Settings", "default_publisher", TEST_WRITER)
		frappe.clear_document_cache("Marketing Settings", "Marketing Settings")
		other = {"assigned_to": TEST_LEAD, "reviewer_technical": TEST_REVIEWER}
		planned, approved = self.item("Planned", **other), self.item("Approved", **other)
		self.assertFalse(has_content_item_permission(planned, "read", TEST_WRITER))
		self.assertFalse(has_content_item_permission(approved, "delete", TEST_WRITER))
		self.assertTrue(has_content_item_permission(approved, "read", TEST_WRITER))
		frappe.set_user(TEST_WRITER)
		names = frappe.get_list("Content Item", filters={"name": ["in", [planned.name, approved.name]]}, pluck="name")
		self.assertEqual(names, [approved.name])


class TestSlaEmails(GuardTestCase):
	def _run(self, **settings):
		values = {"enable_email_notifications": 1, "enable_auto_overdue_flag": 0, "sla_reminder_enabled": 1,
			"sla_reminder_days_before": 3, "business_hours_start": 9, "business_hours_end": 19, **settings}
		for key, value in values.items():
			frappe.db.set_single_value("Marketing Settings", key, value)
		frappe.clear_document_cache("Marketing Settings", "Marketing Settings")
		noon = datetime.combine(frappe.utils.getdate(nowdate()), datetime.min.time()).replace(hour=12)
		with patch("frappe.utils.now_datetime", return_value=noon), patch("frappe.sendmail") as sendmail:
			send_overdue_sla_notifications()
		return " ".join(call.kwargs["subject"] for call in sendmail.call_args_list)

	def test_planned_items_are_never_emailed(self):
		for state, title in (("Planned", "HiddenPlan"), ("In Progress", "VisibleWork")):
			self.item(state, title=title).db_set({"risk_flag": "Late", "due_date": add_days(nowdate(), 3)})
		subjects = self._run(overdue_email_template="Marketing Overdue Alert")
		self.assertIn("VisibleWork", subjects)
		self.assertNotIn("HiddenPlan", subjects)

	def test_reminders_do_not_need_an_overdue_template(self):
		self.item(title="RemindMe").db_set("due_date", add_days(nowdate(), 3))
		self.assertIn("RemindMe", self._run(overdue_email_template=""))


class TestImportAndFiles(GuardTestCase):
	def test_template_download_without_permission_is_a_permission_error(self):
		frappe.set_user(TEST_WRITER)
		self.assertRaises(frappe.PermissionError, download_content_item_template)

	def test_import_leaves_the_commit_to_the_request(self):
		path = frappe.get_site_path("public", "files", "guard_import.csv")
		header = "Title,Format,Description,Content Calendar,Planned Publish Date,Due Date,Assigned To,Reviewer\n"
		row = f'{{}},Blog,Text,2026 Global Marketing Operations Calendar,2026-09-15,{{}},{TEST_WRITER},{TEST_REVIEWER}\n'
		with open(path, "w") as f:
			f.write(header + row.format("Good row", "2026-09-01") + row.format("Bad row", "2026-09-20"))
		try:
			file_doc = frappe.get_doc({"doctype": "File", "file_name": "guard_import.csv", "file_url": "/files/guard_import.csv"})
			file_doc.flags.copy_from_existing_file = True
			file_doc.insert(ignore_permissions=True)
			with patch.object(frappe.db, "commit") as commit:
				result = import_content_items_from_excel(file_url="/files/guard_import.csv")
			commit.assert_not_called()
		finally:
			os.remove(path)
		self.assertEqual((result["created_count"], result["error_count"]), (1, 1))

	def test_file_shared_by_two_items_resolves_for_both(self):
		path = frappe.get_site_path("public", "files", "guard_shared.md")
		with open(path, "w") as f:
			f.write("Shared draft")
		try:
			items = [self.item(), self.item()]
			for item in items:
				record = frappe.get_doc({
					"doctype": "File", "file_name": "guard_shared.md", "file_url": "/files/guard_shared.md",
					"attached_to_doctype": "Content Item", "attached_to_name": item.name,
				})
				record.flags.copy_from_existing_file = True
				record.insert(ignore_permissions=True)
			for item in items:
				file_doc, _path = resolve_site_file("/files/guard_shared.md", 1000, ("Content Item", item.name))
				self.assertEqual(file_doc.attached_to_name, item.name)
			with self.assertRaises(frappe.PermissionError):
				resolve_site_file("/files/guard_shared.md", 1000, ("Content Item", "someone-else"))
		finally:
			os.remove(path)


class TestRetirePromptsPatch(GuardTestCase):
	def test_custom_prompt_is_kept_as_a_comment(self):
		frappe.db.sql(
			"INSERT INTO `tabSingles` (doctype, field, value) VALUES ('Marketing Settings', 'evaluator_default_prompt', 'MY CUSTOM <b>PROMPT</b>')"
		)
		frappe.db.set_single_value("Marketing Settings", "ai_provider", "Custom")
		retire_prompts()
		retire_prompts()
		comments = frappe.get_all("Comment", filters={"reference_doctype": "Marketing Settings", "content": ["like", "%MY CUSTOM%"]})
		self.assertEqual(len(comments), 1)
		self.assertEqual(frappe.db.get_single_value("Marketing Settings", "ai_provider"), "APIM Gateway")
