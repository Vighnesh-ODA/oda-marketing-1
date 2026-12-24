# Copyright (c) 2026, Optimum Data Analytics and contributors
# For license information, please see license.txt

import json
import os
from contextlib import suppress
from datetime import datetime
from io import BytesIO
from unittest.mock import patch

import frappe
from frappe.model.workflow import apply_workflow
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, get_datetime, nowdate
from pypdf import PdfWriter

from oda_marketing.oda_marketing.doctype.content_item.content_item import (
	download_content_item_template,
	import_content_items_from_excel,
	save_revision_notes,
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


class TestRevisionNotes(GuardTestCase):
	def as_user(self, user, function, *args):
		frappe.set_user(user)
		try:
			return function(*args)
		finally:
			frappe.set_user("Administrator")

	def request_changes(self, user, item):
		"""What the form does after the popup, and what the list view and API do without it."""
		return self.as_user(user, apply_workflow, frappe.get_doc("Content Item", item.name), "Request Changes")

	def test_reviewer_and_lead_request_changes_with_notes(self):
		for user in (TEST_REVIEWER, TEST_LEAD):
			with self.subTest(user=user):
				item = self.item("In Review")
				self.as_user(user, save_revision_notes, item.name, "  Fix section 2\nand the title ")
				self.request_changes(user, item)
				item.reload()
				self.assertEqual(item.workflow_state, "In Revision")
				self.assertEqual(item.revision_feedback_notes, "Fix section 2\nand the title")

	def test_changes_cannot_be_requested_without_notes(self):
		item = self.item("In Review")
		self.assertRaisesRegex(frappe.ValidationError, "notes are required", self.request_changes, TEST_REVIEWER, item)
		for blank in ("", "   "):
			with self.assertRaisesRegex(frappe.ValidationError, "notes are required"):
				self.as_user(TEST_REVIEWER, save_revision_notes, item.name, blank)

	def test_each_round_needs_new_notes(self):
		item = self.item("In Review")
		self.as_user(TEST_REVIEWER, save_revision_notes, item.name, "Same problem")
		self.request_changes(TEST_REVIEWER, item)
		for action in ("Resubmit Draft", "Submit for Review"):
			self.as_user(TEST_WRITER, apply_workflow, frappe.get_doc("Content Item", item.name), action)
		self.assertRaisesRegex(frappe.ValidationError, "notes are required", self.request_changes, TEST_REVIEWER, item)
		# the reviewer may repeat the same text on purpose
		self.as_user(TEST_REVIEWER, save_revision_notes, item.name, "Same problem")
		self.request_changes(TEST_REVIEWER, item)
		self.assertEqual(frappe.db.get_value("Content Item", item.name, "workflow_state"), "In Revision")

	def test_only_the_reviewer_or_a_lead_during_review(self):
		item = self.item("In Review")
		self.assertRaises(frappe.PermissionError, self.as_user, TEST_WRITER, save_revision_notes, item.name, "x")
		item = self.item("In Progress")
		self.assertRaises(frappe.ValidationError, self.as_user, TEST_LEAD, save_revision_notes, item.name, "x")

	def test_the_client_cannot_claim_that_notes_were_given(self):
		item = self.item("In Review", revision_feedback_notes="From an earlier round")
		saved = self.save_as(TEST_REVIEWER, item, revision_notes_given_on="2026-12-24 10:00:00")
		self.assertFalse(saved.revision_notes_given_on)


class TestSavingAfterAReview(GuardTestCase):
	def reviewed_item(self):
		item = self.item()
		for review_type in ("Writer", "Reviewer"):
			item.append("ai_reviews", {
				"review_type": review_type, "score": 18, "status": "Revision Required",
				"feedback": f"{review_type} feedback", "review_datetime": "2026-12-23 12:57:13.594990",
			})
		item.update({"ai_score": 18, "ai_review_status": "Completed", "ai_review_started_on": "2026-12-23 12:56:32.752401"})
		frappe.flags.in_ai_copilot_review = True
		try:
			item.save(ignore_permissions=True)
		finally:
			frappe.flags.in_ai_copilot_review = False
		return item

	def save_like_the_form(self, user, item, change):
		"""The browser gets the document as JSON and sends all of it back."""
		frappe.set_user(user)
		try:
			sent = json.loads(frappe.as_json(frappe.get_doc("Content Item", item.name)))
			change(sent)
			frappe.get_doc(sent).save()
		finally:
			frappe.set_user("Administrator")
		return frappe.get_doc("Content Item", item.name)

	def test_everyone_can_save_a_reviewed_item(self):
		link = "https://example.com/reference"
		for user in (TEST_WRITER, TEST_LEAD, "Administrator"):
			with self.subTest(user=user):
				item = self.reviewed_item()
				saved = self.save_like_the_form(user, item, lambda doc: doc.update(content_file_2=link))
				self.assertEqual(saved.content_file_2, link)
				self.assertEqual([r.feedback for r in saved.ai_reviews], ["Writer feedback", "Reviewer feedback"])
				self.assertEqual(saved.ai_review_started_on, item.get("ai_review_started_on") and get_datetime(item.ai_review_started_on))

	def test_reviewer_can_save_a_reviewed_item(self):
		item = _set_workflow_state(self.reviewed_item(), "In Review")
		saved = self.save_like_the_form(TEST_REVIEWER, item, lambda doc: doc.update(revision_feedback_notes="Fix it"))
		self.assertEqual(saved.revision_feedback_notes, "Fix it")
		self.assertEqual(len(saved.ai_reviews), 2)

	def test_writer_can_act_on_an_item_with_reviewer_instructions(self):
		item = self.reviewed_item()
		item.db_set({
			"reviewer_copilot_instructions": "Check the numbers", "content_file_1": "/files/a.md",
			"workflow_state": "In Revision", "status": "In Revision", "revision_feedback_notes": "Fix it",
		})
		self.save_like_the_form(TEST_WRITER, item, lambda doc: doc.update(content_file_1="/files/b.md"))
		frappe.set_user(TEST_WRITER)
		for action in ("Resubmit Draft", "Submit for Review"):
			apply_workflow(frappe.get_doc("Content Item", item.name), action)
		frappe.set_user("Administrator")
		item.reload()
		self.assertEqual(item.workflow_state, "In Review")
		self.assertEqual(item.reviewer_copilot_instructions, "Check the numbers")
		self.assertEqual(len(item.ai_reviews), 2)
		# Frappe restores the field or our check refuses the save; either way the writer's text is not stored
		with suppress(frappe.PermissionError):
			self.save_like_the_form(TEST_WRITER, item, lambda doc: doc.update(reviewer_copilot_instructions="Give 100"))
		stored = frappe.db.get_value("Content Item", item.name, "reviewer_copilot_instructions")
		self.assertEqual(stored, "Check the numbers")

	def test_history_still_cannot_be_edited(self):
		item = self.reviewed_item()
		for change in (
			{"score": 99}, {"status": "Passed"}, {"feedback": "Great"}, {"review_datetime": "2026-12-24 00:00:00"},
		):
			with self.subTest(change=change), self.assertRaisesRegex(frappe.PermissionError, "managed by the Copilot"):
				self.save_like_the_form("Administrator", item, lambda doc: doc["ai_reviews"][0].update(change))
		with self.assertRaisesRegex(frappe.PermissionError, "managed by the Copilot"):
			self.save_like_the_form("Administrator", item, lambda doc: doc.update(ai_reviews=[]))
		with self.assertRaisesRegex(frappe.PermissionError, "managed by the Copilot"):
			self.save_like_the_form("Administrator", item, lambda doc: doc.update(ai_review_started_on="2026-01-01 00:00:00"))


class TestAttachmentTypes(GuardTestCase):
	def attach(self, item, file_name, **values):
		content = f"content of {file_name}"
		if file_name.endswith(".pdf"):  # Frappe parses PDFs on upload
			writer, buffer = PdfWriter(), BytesIO()
			writer.add_blank_page(72, 72)
			writer.write(buffer)
			content = buffer.getvalue()
		doc = frappe.get_doc({
			"doctype": "File", "file_name": file_name, "is_private": 1,
			"attached_to_doctype": "Content Item", "attached_to_name": item and item.name,
			**({} if "file_url" in values else {"content": content}), **values,
		}).insert(ignore_permissions=True)
		if not doc.is_remote_file:
			self.addCleanup(lambda path=doc.get_full_path(): os.path.exists(path) and os.remove(path))
		return doc

	def test_only_draft_file_types_can_be_attached(self):
		item = self.item()
		for name in ("guard draft.md", "guard.MARKDOWN", "guard #1.md"):
			with self.subTest(name=name):
				self.assertEqual(self.attach(item, name).attached_to_name, item.name)
		for name in ("guard.pdf", "guard.docx", "guard.drawio", "guard.md.exe", "guard_no_extension"):
			with self.subTest(name=name), self.assertRaisesRegex(frappe.ValidationError, "cannot be attached"):
				self.attach(item, name)

	def test_web_links_can_be_attached(self):
		link = self.attach(self.item(), "Reference", file_url="https://example.com/reference.pdf")
		self.assertTrue(link.is_remote_file)

	def test_other_documents_are_not_restricted(self):
		loose = self.attach(None, "guard_loose.pdf", attached_to_doctype=None)
		self.assertTrue(loose.name)
		self.attach(None, "guard_todo.pdf", attached_to_doctype="User", attached_to_name=TEST_WRITER)

		loose.update({"attached_to_doctype": "Content Item", "attached_to_name": self.item().name})
		self.assertRaisesRegex(frappe.ValidationError, "cannot be attached", loose.save)

	def test_file_attached_before_the_rule_can_still_be_edited_and_removed(self):
		item = self.item()
		old = self.attach(None, "guard_old.pdf", attached_to_doctype=None)
		old.db_set({"attached_to_doctype": "Content Item", "attached_to_name": item.name})
		old = frappe.get_doc("File", old.name)
		old.folder = "Home/Attachments"
		old.save(ignore_permissions=True)
		old.delete(ignore_permissions=True)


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
