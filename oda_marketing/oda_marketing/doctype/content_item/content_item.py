# Copyright (c) 2026, Optimum Data Analytics and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, flt, get_datetime, getdate, nowdate, now_datetime, get_url

from oda_marketing.oda_marketing.ai_engine.feedback_view import build_report
from oda_marketing.oda_marketing.file_security import get_unsupported_extension

# Fields only a non-author Lead may change, unless EDITABLE_FIELDS grants an exception.
LOCKED_FIELDS = (
	"title", "content_type", "description", "industry_domains", "content_calendar",
	"planned_publish_date", "due_date", "assigned_to", "reviewer_technical",
	"reminder_1_days_before", "reminder_2_days_before", "risk_flag", "brief_accepted_on",
	"published_url", "content_file_1", "content_file_2", "content_file_3", "notes",
	"revision_feedback_notes",
)
DRAFT_FIELDS = frozenset({"content_file_1", "content_file_2", "content_file_3", "notes"})

# (document role, saved workflow state) -> fields that role may change in that state
EDITABLE_FIELDS = {
	("Writer", "In Progress"): DRAFT_FIELDS,
	("Writer", "In Revision"): DRAFT_FIELDS,
	("Reviewer", "In Review"): frozenset({"revision_feedback_notes"}),
	("Publisher", "Approved"): frozenset({"published_url"}),
	("Publisher", "Published"): frozenset({"published_url"}),
}


# Spreadsheet headers accepted for the domains column, after normalisation
DOMAIN_COLUMNS = ("industry_domains", "industry_domain", "practice_area", "domains", "domain")


def split_domains(value, valid_domains):
	"""Split a spreadsheet cell into domain names, matching valid ones regardless of case."""
	by_lower = {domain.lower(): domain for domain in valid_domains}
	value = str(value or "").strip()
	# A single domain may itself contain a separator.
	parts = [value] if value.lower() in by_lower else re.split(r"[,;|\n]", value)
	names = [by_lower.get(part.strip().lower(), part.strip()) for part in parts if part.strip()]
	return list(dict.fromkeys(names))


class ContentItem(Document):
	def onload(self):
		"""Send the form what this user may edit and see. AI fields themselves are Lead-only (permlevel 1)."""
		self.set_onload("editable_fields", self.get_editable_fields())
		role = self.get_user_effective_role()
		rows = self.ai_reviews or []
		if role == "Lead":
			self.set_onload("copilot_reports", [
				report for report in (self._latest_report("Writer"), self._latest_report("Reviewer")) if report
			])
			self.set_onload("copilot_history", {
				row.name: build_report(row.feedback, row.score, row.status) for row in rows
			})
			return
		report = self._latest_report(role) if role in ("Writer", "Reviewer") else None
		self.set_onload("copilot_reports", [report] if report else [])
		self.set_onload("copilot_review_count", len([row for row in rows if row.review_type == role]))

	def _latest_report(self, review_type):
		"""Formatted parts of the newest review of this type, for display."""
		rows = [row for row in (self.ai_reviews or []) if row.review_type == review_type]
		if rows:
			report = build_report(rows[-1].feedback, rows[-1].score, rows[-1].status)
		else:
			# Items reviewed before the history table existed
			report = build_report(self.get(f"{review_type.lower()}_copilot_feedback"))
		if report:
			report.update(review_type=review_type, reviewed_on=rows[-1].review_datetime if rows else None)
		return report

	def as_dict(self, *args, **kwargs):
		data = super().as_dict(*args, **kwargs)
		if getattr(frappe.flags, "in_ai_copilot_review", False):
			return data

		role = self.get_user_effective_role()
		if role == "Lead":
			return data

		review_type = role if role in ("Writer", "Reviewer") else None
		for fieldname in (
			"writer_copilot_feedback",
			"reviewer_copilot_feedback",
			"ai_copilot_feedback",
			"ai_generated_prompt",
			"reviewer_copilot_instructions",
			"ai_review_started_on",
			"ai_review_job_token",
		):
			data[fieldname] = None

		if review_type:
			own_feedback_field = f"{review_type.lower()}_copilot_feedback"
			data[own_feedback_field] = self.get(own_feedback_field)
			if review_type == "Reviewer":
				data["reviewer_copilot_instructions"] = self.get("reviewer_copilot_instructions")

		if "ai_reviews" in data:
			data["ai_reviews"] = [
				{
					key: row.get(key)
					for key in ("name", "review_type", "review_datetime", "score", "status", "feedback")
				}
				for row in data["ai_reviews"]
				if review_type and row.get("review_type") == review_type
			]
			data["ai_score"] = data["ai_reviews"][-1]["score"] if data["ai_reviews"] else None
		else:
			data["ai_score"] = None
		return data

	def validate(self):
		self.remove_duplicate_domains()
		self.validate_description_length()
		self.validate_assigned_to_reviewer_mutual_exclusion()
		self.validate_creation_permissions()
		self.validate_field_edit_permissions()
		self.validate_ai_fields()
		self.stamp_revision_notes()
		self.validate_workflow_transition_permissions()
		self.sync_status_with_workflow()
		self.validate_due_date_with_publish_date()
		self.validate_publish_date_with_calendar()
		self.check_overdue_sla()
		self.validate_attachment_file_formats()
		self.validate_primary_attachment_mandatory()
		self.validate_technical_reviewer_mandatory()
		self.validate_revision_notes()
		self.validate_published_url_mandatory()
		self.stamp_brief_accepted_on()

	def remove_duplicate_domains(self):
		"""Keep the first row per domain, so no count or prompt includes one twice."""
		rows = {row.industry_domain: row for row in reversed(self.industry_domains or [])}
		if len(rows) < len(self.industry_domains or []):
			self.industry_domains = [row for row in self.industry_domains if rows[row.industry_domain] is row]
			for idx, row in enumerate(self.industry_domains, 1):
				row.idx = idx

	def validate_workflow_transition_permissions(self):
		if frappe.flags.ignore_permissions or self.flags.ignore_permissions or getattr(self.flags, "ignore_workflow", False):
			return
		before = self.get_doc_before_save()
		if not before:
			return

		curr_state = getattr(self, "workflow_state", None) or getattr(self, "status", None)
		prev_state = getattr(before, "workflow_state", None) or getattr(before, "status", None)

		if not curr_state or not prev_state or curr_state == prev_state:
			return

		user = frappe.session.user
		if user == "Administrator":
			return

		user_lower = (user or "").lower()
		# Use the saved assignment as well, so reassigning the item in this save cannot unlock approval.
		writers = {(before.assigned_to or "").lower(), (self.assigned_to or "").lower()}
		reviewer_lower = (before.reviewer_technical or "").lower()

		is_doc_writer = user_lower in writers
		is_doc_reviewer = (user_lower == reviewer_lower)
		roles = frappe.get_roles(user)
		is_lead = ("Marketing Lead" in roles or "System Manager" in roles) and not is_doc_writer

		# Review & Approval transitions: ONLY reviewer or Lead (who is NOT the writer)
		if prev_state == "In Review" and curr_state in ["In Revision", "Approved"]:
			if is_doc_writer:
				frappe.throw(
					_("As the assigned writer, you cannot review, approve, or request changes on your own deliverable."),
					frappe.PermissionError
				)
			if not is_doc_reviewer and not is_lead:
				frappe.throw(
					_("Only the assigned Reviewer (<b>{0}</b>) or a Marketing Lead can review this deliverable.").format(self.reviewer_technical or "Reviewer"),
					frappe.PermissionError
				)

		# Drafting / Resubmission transitions: ONLY writer or Lead
		if prev_state in ["Briefed", "In Revision"] and curr_state == "In Progress":
			if is_doc_reviewer and not is_doc_writer and not is_lead:
				frappe.throw(
					_("Only the assigned Writer (<b>{0}</b>) can accept the brief and work on drafts.").format(self.assigned_to or "Writer"),
					frappe.PermissionError
				)

		if prev_state == "In Progress" and curr_state == "In Review":
			if is_doc_reviewer and not is_doc_writer and not is_lead:
				frappe.throw(
					_("Only the assigned Writer (<b>{0}</b>) can submit this deliverable for review.").format(self.assigned_to or "Writer"),
					frappe.PermissionError
				)

		# Publishing transition: ONLY Lead / Publisher (not writer)
		if prev_state == "Approved" and curr_state == "Published":
			from oda_marketing.permissions import is_content_item_publisher
			is_publisher = is_content_item_publisher(user, self)
			if is_doc_writer or not (is_lead or is_publisher):
				frappe.throw(_("Only Marketing Leads and Publishers can mark deliverables as Published."), frappe.PermissionError)

	def before_insert(self):
		if self.assigned_to:
			self.owner = self.assigned_to
		self.sync_status_with_workflow()
		if not getattr(self, "reminder_1_days_before", None):
			settings = frappe.get_single("Marketing Settings")
			if getattr(settings, "sla_reminder_enabled", 0):
				self.reminder_1_days_before = int(getattr(settings, "sla_reminder_days_before", 3) or 3)

	def validate_assigned_to_reviewer_mutual_exclusion(self):
		"""Ensures the assigned writer cannot review their own content."""
		if self.assigned_to and self.reviewer_technical:
			if self.assigned_to.strip().lower() == self.reviewer_technical.strip().lower():
				frappe.throw(
					_("The <b>Assigned To</b> writer cannot be the same user as the <b>Reviewer</b>. A creator cannot review their own deliverable."),
					frappe.ValidationError
				)

	def get_user_effective_role(self, user=None):
		"""Determines the user's role specifically in the context of THIS document."""
		if not user:
			user = frappe.session.user
		if user == "Administrator":
			return "Lead"

		user_lower = (user or "").lower()
		assigned_lower = (self.assigned_to or "").lower()

		# Ground Rule: Document-level assigned author acts strictly as Writer for this deliverable
		if user_lower == assigned_lower:
			return "Writer"

		# Global administrative authority (Marketing Lead / System Manager)
		roles = frappe.get_roles(user)
		if "Marketing Lead" in roles or "System Manager" in roles:
			return "Lead"

		# Document-level reviewer assignment takes effect for non-Lead users
		reviewer_lower = (self.reviewer_technical or "").lower()
		if user_lower == reviewer_lower:
			return "Reviewer"

		return "Writer"

	def validate_description_length(self):
		if self.description and len(str(self.description).strip()) > 500:
			frappe.throw(
				_("<b>Description</b> exceeds maximum limit of 500 characters. (Current length: {0} characters)").format(len(str(self.description).strip())),
				frappe.ValidationError
			)


	def is_lead_user(self, user=None):
		if not user:
			user = frappe.session.user
		if user == "Administrator":
			return True
		roles = frappe.get_roles(user)
		return "Marketing Lead" in roles or "System Manager" in roles

	def is_reviewer_user(self, user=None):
		if not user:
			user = frappe.session.user
		if user == "Administrator":
			return True
		return (user or "").lower() == (self.reviewer_technical or "").lower()

	def validate_creation_permissions(self):
		if frappe.flags.ignore_permissions or self.flags.ignore_permissions:
			return
		if self.is_new() and not self.is_lead_user():
			frappe.throw(_("Only <b>Marketing Leads</b> can create new Content Items."), frappe.PermissionError)

	def get_editable_fields(self, user=None):
		"""Fields a non-Lead may change in the current state, or None when nothing is restricted."""
		user = user or frappe.session.user
		if self.get_user_effective_role(user) == "Lead":
			return None

		from oda_marketing.permissions import is_content_item_publisher

		user_lower = (user or "").lower()
		is_writer = user_lower == (self.assigned_to or "").lower()
		roles = []
		if is_writer:
			roles.append("Writer")
		elif user_lower == (self.reviewer_technical or "").lower():
			roles.append("Reviewer")
		if not is_writer and is_content_item_publisher(user, self):
			roles.append("Publisher")

		state = self.workflow_state or self.status or "Planned"
		allowed = set()
		for role in roles:
			allowed |= EDITABLE_FIELDS.get((role, state), frozenset())
		return sorted(allowed)

	def _comparable_value(self, fieldname):
		value = self.get(fieldname)
		fieldtype = self.meta.get_field(fieldname).fieldtype
		if fieldtype == "Table MultiSelect":
			return sorted(row.industry_domain or "" for row in (value or []))
		if fieldtype == "Date":
			return str(getdate(value)) if value else ""
		if fieldtype == "Datetime":
			return str(get_datetime(value)) if value else ""
		if fieldtype == "Int":
			return cint(value)
		return str(value or "")

	def validate_field_edit_permissions(self):
		"""Enforce EDITABLE_FIELDS against the saved document. Form read-only flags are not a boundary."""
		if frappe.flags.ignore_permissions or self.flags.ignore_permissions or self.is_new():
			return
		before = self.get_doc_before_save()
		if not before:
			return
		allowed = before.get_editable_fields()
		if allowed is None:
			return

		for fieldname in LOCKED_FIELDS:
			if fieldname in allowed or self._comparable_value(fieldname) == before._comparable_value(fieldname):
				continue
			frappe.throw(
				_("You cannot change <b>{0}</b> while this item is <b>{1}</b>.").format(
					_(self.meta.get_label(fieldname)), _(before.workflow_state or before.status or "Planned")
				),
				frappe.PermissionError,
			)

	def validate_ai_fields(self):
		if getattr(frappe.flags, "in_ai_copilot_review", False):
			return

		protected_fields = (
			"ai_score",
			"ai_review_status",
			"ai_review_error",
			"ai_review_started_on",
			"ai_review_job_token",
			"writer_copilot_feedback",
			"reviewer_copilot_feedback",
			"ai_copilot_feedback",
			"ai_generated_prompt",
			"ai_reviews",
		)
		before = self.get_doc_before_save()
		role = (before or self).get_user_effective_role()
		visible_before = before.as_dict() if before else {}
		for fieldname in protected_fields:
			current = self.get(fieldname)
			if before and fieldname == "ai_reviews":
				current_rows = [
					self._review_row_key(row) for row in (current or [])
				]
				persisted_rows = [
					self._review_row_key(row) for row in (before.get(fieldname) or [])
				]
				visible_rows = [
					self._review_row_key(row) for row in (visible_before.get(fieldname) or [])
				]
				changed = current_rows != persisted_rows and current_rows != visible_rows
			else:
				persisted_value = before.get(fieldname) if before else None
				visible_value = visible_before.get(fieldname)
				if fieldname == "ai_review_started_on":
					current, persisted_value, visible_value = map(
						self._comparable_datetime, (current, persisted_value, visible_value)
					)
				changed = before and current != persisted_value and current != visible_value
				if (
					before
					and fieldname == "ai_score"
					and current in (None, 0, 0.0)
					and persisted_value in (None, 0, 0.0)
					and visible_value in (None, 0, 0.0)
				):
					changed = False
			if before and changed:
				frappe.throw(
					_("AI evaluation field <b>{0}</b> is managed by the Copilot and cannot be edited directly.").format(
						self.meta.get_label(fieldname) or fieldname
					),
					frappe.PermissionError,
				)
			if before:
				self.set(fieldname, before.get(fieldname))
			if not before and current not in (None, "", "Not Started", []):
				frappe.throw(
					_("AI evaluation fields are managed by the Copilot and cannot be set directly."),
					frappe.PermissionError,
				)

		if before:
			# A form save sends what the user can see (blank for a writer); a workflow action reloads
			# the stored value. Neither is an edit.
			unchanged = {
				before.get("reviewer_copilot_instructions") or "",
				visible_before.get("reviewer_copilot_instructions") or "",
			}
			if (self.get("reviewer_copilot_instructions") or "") not in unchanged and role not in ("Reviewer", "Lead"):
				frappe.throw(
					_("Only the assigned reviewer or a Marketing Lead can edit Copilot reviewer instructions."),
					frappe.PermissionError,
				)
			if role not in ("Reviewer", "Lead"):
				self.reviewer_copilot_instructions = before.reviewer_copilot_instructions

	def _review_row_key(self, row):
		get_value = row.get if hasattr(row, "get") else lambda key: getattr(row, key, None)
		return (
			get_value("name"),
			get_value("review_type"),
			self._comparable_datetime(get_value("review_datetime")),
			flt(get_value("score")),
			get_value("status") or "",
			get_value("feedback") or "",
		)

	@staticmethod
	def _comparable_datetime(value):
		"""The form sends datetimes back as text, the database returns datetime objects."""
		return str(get_datetime(value)) if value else None

	def sync_status_with_workflow(self):
		wf_state = getattr(self, "workflow_state", None)
		if wf_state:
			self.status = wf_state
		elif not getattr(self, "status", None):
			self.status = "Planned"

	def validate_due_date_with_publish_date(self):
		if self.due_date and self.planned_publish_date:
			if getdate(self.due_date) > getdate(self.planned_publish_date):
				frappe.throw(
					_("Due Date cannot be later than Planned Publish Date."),
					frappe.ValidationError,
				)

	def validate_publish_date_with_calendar(self):
		if self.content_calendar and self.planned_publish_date:
			cal = frappe.get_doc("Content Calendar", self.content_calendar)
			pub_date = getdate(self.planned_publish_date)
			if cal.from_date and pub_date < getdate(cal.from_date):
				frappe.throw(_("Planned Publish Date ({0}) cannot be before Content Calendar start date ({1}).").format(self.planned_publish_date, cal.from_date))
			if cal.to_date and pub_date > getdate(cal.to_date):
				frappe.throw(_("Planned Publish Date ({0}) cannot be after Content Calendar end date ({1}).").format(self.planned_publish_date, cal.to_date))

	def check_overdue_sla(self):
		settings = frappe.get_single("Marketing Settings")
		if getattr(settings, "enable_auto_overdue_flag", 0):
			is_open = getattr(self, "workflow_state", None) not in ["Approved", "Published"]
			is_late = bool(self.due_date and is_open and getdate(nowdate()) > getdate(self.due_date))
			if is_late:
				self.risk_flag = "Late"
			elif self.risk_flag == "Late":
				self.risk_flag = "On track"

	def validate_attachment_file_formats(self):
		"""Restricts attachment fields to Markdown files (.md, .markdown), Images (.png, .svg, .jpeg, .jpg, .webp, .gif), or web links (http/https). PDF, DOCX, and other formats are restricted."""
		attachment_fields = [
			("content_file_1", "Primary Content Draft"),
			("content_file_2", "Supporting Asset 1"),
			("content_file_3", "Supporting Asset 2")
		]

		for fieldname, label in attachment_fields:
			ext = get_unsupported_extension(getattr(self, fieldname, None))
			if ext:
				frappe.throw(
					_("<b>{0}</b> has an unsupported file format (<code>{1}</code>). Only <b>Markdown files (.md, .markdown)</b>, <b>Images (.png, .svg, .jpeg, .jpg, .webp)</b>, or <b>Web Links (http/https)</b> are allowed. (PDF, DOCX, and other formats are restricted).").format(label, frappe.utils.escape_html(ext)),
					frappe.ValidationError
				)

	def validate_primary_attachment_mandatory(self):
		target_states = ["In Review", "Approved", "Published"]
		if getattr(self, "workflow_state", None) in target_states and not self.content_file_1:
			frappe.throw(_("<b>Primary Content Draft (content_file_1)</b> is mandatory before submitting for review or publishing."))

	def validate_technical_reviewer_mandatory(self):
		if getattr(self, "workflow_state", None) == "In Review" and not self.reviewer_technical:
			frappe.throw(_("<b>Reviewer</b> must be assigned before submitting for Review."))

	def stamp_revision_notes(self):
		"""Record when notes were given in the current review round. Never taken from the client."""
		before = self.get_doc_before_save()
		if not before:
			self.revision_notes_given_on = None
			return
		self.revision_notes_given_on = before.revision_notes_given_on
		if before.workflow_state == "In Review":
			notes_changed = (self.revision_feedback_notes or "") != (before.revision_feedback_notes or "")
			if notes_changed or self.flags.revision_notes_given:
				self.revision_notes_given_on = now_datetime()
		elif self.workflow_state == "In Review":
			self.revision_notes_given_on = None  # a new round needs new notes

	def validate_revision_notes(self):
		before = self.get_doc_before_save()
		if before and before.workflow_state == "In Review" and self.workflow_state == "In Revision":
			if not (self.revision_feedback_notes or "").strip() or not self.revision_notes_given_on:
				frappe.throw(
					_("Revision notes are required to request changes. Open the item and choose <b>Request Changes</b> to enter them."),
					title=_("Revision Notes Required"),
				)
		if getattr(self, "workflow_state", None) == "In Revision" and not getattr(self, "revision_feedback_notes", None):
			frappe.throw(_("<b>Revision Feedback / Notes</b> are mandatory when requesting revisions."))

	def validate_published_url_mandatory(self):
		if getattr(self, "workflow_state", None) == "Published" and not getattr(self, "published_url", None):
			frappe.throw(_("<b>Published URL</b> is mandatory when marking a deliverable as Published."))

	def stamp_brief_accepted_on(self):
		"""Auto-stamp brief_accepted_on when writer transitions from Briefed to In Progress."""
		if getattr(self, "workflow_state", None) == "In Progress" and not getattr(self, "brief_accepted_on", None):
			before = self.get_doc_before_save()
			if before and getattr(before, "workflow_state", None) == "Briefed":
				self.brief_accepted_on = now_datetime()

	def get_user_full_name(self, user_email):
		if not user_email:
			return "Team Member"
		first_name, last_name = frappe.db.get_value("User", user_email, ["first_name", "last_name"]) or (None, None)
		if first_name:
			return f"{first_name} {last_name or ''}".strip()

		if "@" in user_email:
			username_part = user_email.split("@")[0]
			formatted = username_part.replace(".", " ").replace("_", " ").title()
			return formatted

		return user_email

	def get_file_link_html(self, file_path, label="View Primary Draft"):
		if not file_path:
			return ""
		from urllib.parse import urlsplit

		from frappe.utils import escape_html

		parsed = urlsplit(file_path)
		if parsed.scheme:
			if parsed.scheme not in ("http", "https") or not parsed.netloc:
				return ""
			full_url = file_path
		elif file_path.startswith("/") and not file_path.startswith("//"):
			full_url = get_url(file_path)
		else:
			return ""

		return f'<a href="{escape_html(full_url)}" target="_blank" rel="noopener noreferrer" style="color: #2563eb; text-decoration: underline; font-weight: 600;">{escape_html(label)}</a>'

	def get_publisher_email(self):
		"""Returns the format-specific publisher from Content Item Option, falling back to Marketing Settings."""
		if self.content_type and frappe.db.exists("Content Item Option", self.content_type):
			format_publisher = frappe.db.get_value("Content Item Option", self.content_type, "default_publisher")
			if format_publisher:
				return format_publisher
		settings = frappe.get_single("Marketing Settings")
		return getattr(settings, "default_publisher", None)

	def get_template_context(self):
		publisher_email = self.get_publisher_email()
		item_url = get_url(f"/desk/content-item/{self.name}")

		context = {
			"doc": self,
			"content_item_url": item_url,
			"creator_name": self.get_user_full_name(self.owner),
			"assigned_to_name": self.get_user_full_name(self.assigned_to),
			"reviewer_technical_name": self.get_user_full_name(self.reviewer_technical),
			"publisher_name": self.get_user_full_name(publisher_email),
			"content_file_1_link": self.get_file_link_html(self.content_file_1, "View Primary Content Draft"),
			"content_file_2_link": self.get_file_link_html(self.content_file_2, "View Supporting Asset 1"),
			"content_file_3_link": self.get_file_link_html(self.content_file_3, "View Supporting Asset 2"),
		}
		return context

	def on_update(self):
		self.trigger_workflow_notifications()
		self.trigger_system_notifications()

	def trigger_system_notifications(self):
		"""Sends targeted Frappe In-App Bell 🔔 Notifications to the specific user involved."""
		previous_doc = self.get_doc_before_save()
		previous_state = getattr(self.flags, "previous_workflow_state", None) or (previous_doc.workflow_state if previous_doc else None)
		current_state = self.workflow_state

		if previous_state == current_state or not current_state:
			return

		target_user = None
		subject = None

		if current_state == "Briefed" and self.assigned_to:
			target_user = self.assigned_to
			subject = f"Assigned Deliverable: '{self.title}' (Brief Issued)"

		elif current_state == "In Review" and self.reviewer_technical:
			target_user = self.reviewer_technical
			subject = f"Review Required: '{self.title}'"

		elif current_state == "In Revision" and self.assigned_to:
			target_user = self.assigned_to
			subject = f"Revisions Requested: '{self.title}'"

		elif current_state == "Approved":
			publisher = self.get_publisher_email()
			if publisher:
				target_user = publisher
				subject = f"Approved for Publishing: '{self.title}'"

		elif current_state == "Published" and self.assigned_to:
			target_user = self.assigned_to
			subject = f"Congratulations! Deliverable Published: '{self.title}'"

		if target_user and subject:
			try:
				if frappe.db.exists("User", target_user):
					doc_n = frappe.get_doc({
						"doctype": "Notification Log",
						"subject": subject,
						"for_user": target_user,
						"type": "Alert",
						"document_type": "Content Item",
						"document_name": self.name,
						"email_content": f"Deliverable '{self.title}' status is now {current_state}."
					})
					doc_n.insert(ignore_permissions=True)
			except Exception as e:
				frappe.log_error(f"Failed to insert in-app Notification Log for {target_user}: {str(e)}")

	def trigger_workflow_notifications(self):
		settings = frappe.get_single("Marketing Settings")
		if not settings.enable_email_notifications:
			return

		previous_doc = self.get_doc_before_save()
		previous_state = getattr(self.flags, "previous_workflow_state", None) or (previous_doc.workflow_state if previous_doc else None)
		current_state = self.workflow_state

		if previous_state == current_state or not current_state:
			return

		recipients = set()
		cc = set()
		template_name = None

		publisher_email = self.get_publisher_email()

		if current_state == "Briefed":
			if self.assigned_to:
				recipients.add(self.assigned_to)
			if self.owner and self.owner != self.assigned_to:
				cc.add(self.owner)
			template_name = settings.writer_email_template

		elif current_state == "In Review":
			if self.reviewer_technical:
				recipients.add(self.reviewer_technical)
			template_name = settings.reviewer_email_template

		elif current_state == "In Revision":
			if self.assigned_to:
				recipients.add(self.assigned_to)
			if self.owner and self.owner != self.assigned_to:
				cc.add(self.owner)
			template_name = settings.writer_email_template

		elif current_state == "Approved":
			if publisher_email:
				recipients.add(publisher_email)
			if self.owner and self.owner != publisher_email:
				cc.add(self.owner)
			if self.assigned_to and self.assigned_to != publisher_email:
				cc.add(self.assigned_to)
			template_name = settings.publisher_email_template

		elif current_state == "Published":
			if self.assigned_to:
				recipients.add(self.assigned_to)
			template_name = getattr(settings, "published_email_template", None)

		if recipients and template_name and frappe.db.exists("Email Template", template_name):
			try:
				tmpl = frappe.get_doc("Email Template", template_name)
				ctx = self.get_template_context()

				subject = frappe.render_template(tmpl.subject, ctx)
				message = frappe.render_template(tmpl.response, ctx)

				frappe.sendmail(
					recipients=list(recipients),
					cc=list(cc),
					subject=subject,
					message=message,
					now=False
				)
			except Exception as e:
				frappe.log_error(f"Failed to send workflow email for Content Item {self.name}: {str(e)}")


def send_overdue_sla_notifications():
	"""Recompute overdue flags and send deduplicated SLA notifications during site business hours."""
	settings = frappe.get_single("Marketing Settings")
	today = getdate(nowdate())

	current_hour = frappe.utils.now_datetime().hour
	start_hour = int(getattr(settings, "business_hours_start", 9) or 9)
	end_hour = int(getattr(settings, "business_hours_end", 19) or 19)

	def iter_items(filters, fields):
		last_name = ""
		while True:
			batch_filters = dict(filters)
			if last_name:
				batch_filters["name"] = [">", last_name]
			batch = frappe.get_all(
				"Content Item",
				filters=batch_filters,
				fields=fields,
				order_by="name asc",
				limit_page_length=200,
			)
			if not batch:
				return
			for row in batch:
				yield row
			last_name = batch[-1].name

	if getattr(settings, "enable_auto_overdue_flag", 0):
		open_states = {"workflow_state": ["not in", ["Approved", "Published"]]}
		for row in iter_items(
			{**open_states, "due_date": ["<", today], "risk_flag": ["!=", "Late"]},
			["name"],
		):
			frappe.db.set_value("Content Item", row.name, "risk_flag", "Late", update_modified=False)

		for row in iter_items({"risk_flag": "Late"}, ["name", "due_date", "workflow_state", "status"]):
			state = row.workflow_state or row.status or "Planned"
			if state in ("Approved", "Published") or not row.due_date or getdate(row.due_date) >= today:
				frappe.db.set_value("Content Item", row.name, "risk_flag", "On track", update_modified=False)

	if not settings.enable_email_notifications or not is_business_hour(current_hour, start_hour, end_hour):
		return

	# Planned items are private to Leads, so writers and reviewers get no email about them.
	emailable_states = ["not in", ["Planned", "Approved", "Published"]]

	template_name = getattr(settings, "overdue_email_template", None)
	if template_name and frappe.db.exists("Email Template", template_name):
		_send_overdue_emails(iter_items, emailable_states, template_name, today)

	reminder_template = "Marketing Due Date Reminder"
	if frappe.db.exists("Email Template", reminder_template):
		_send_due_date_reminders(iter_items, emailable_states, reminder_template, settings, today)


def _send_overdue_emails(iter_items, emailable_states, template_name, today):
	tmpl = frappe.get_doc("Email Template", template_name)

	for item_data in iter_items(
		{
			"risk_flag": "Late",
			"workflow_state": emailable_states,
		},
		["name", "last_overdue_notified_on"],
	):
		if item_data.last_overdue_notified_on and getdate(item_data.last_overdue_notified_on) == today:
			continue

		item = frappe.get_doc("Content Item", item_data.name)
		recipients = set()
		if item.assigned_to:
			recipients.add(item.assigned_to)
		if item.reviewer_technical:
			recipients.add(item.reviewer_technical)

		if recipients:
			try:
				ctx = item.get_template_context()
				subject = frappe.render_template(tmpl.subject, ctx)
				message = frappe.render_template(tmpl.response, ctx)

				frappe.sendmail(
					recipients=list(recipients),
					subject=subject,
					message=message,
					now=True
				)
				item.db_set("last_overdue_notified_on", today, update_modified=False)
			except Exception as e:
				frappe.log_error(
					title="Overdue SLA email failed",
					message=f"Content Item {item.name}: {type(e).__name__}",
				)


def _send_due_date_reminders(iter_items, emailable_states, template_name, settings, today):
	reminder_tmpl = frappe.get_doc("Email Template", template_name)
	default_days_before = None
	if getattr(settings, "sla_reminder_enabled", 0):
		default_days_before = int(getattr(settings, "sla_reminder_days_before", 3) or 3)

	for item_data in iter_items(
		{
			"workflow_state": emailable_states,
		},
		[
			"name",
			"due_date",
			"reminder_1_days_before",
			"reminder_2_days_before",
			"last_sla_reminder_sent_on",
		],
	):
		if item_data.last_sla_reminder_sent_on and getdate(item_data.last_sla_reminder_sent_on) == today:
			continue
		if not item_data.due_date:
			continue

		due_date = getdate(item_data.due_date)

		reminder_offsets = set()
		if default_days_before is not None:
			reminder_offsets.add(default_days_before)
		if item_data.reminder_1_days_before:
			reminder_offsets.add(int(item_data.reminder_1_days_before))
		if item_data.reminder_2_days_before:
			reminder_offsets.add(int(item_data.reminder_2_days_before))

		matched_days = next(
			(days for days in sorted(reminder_offsets) if getdate(add_days(due_date, -days)) == today),
			None,
		)
		if matched_days is not None:
			item = frappe.get_doc("Content Item", item_data.name)
			recipients = set()
			if item.assigned_to:
				recipients.add(item.assigned_to)
			if item.reviewer_technical:
				recipients.add(item.reviewer_technical)

			if recipients:
				try:
					ctx = item.get_template_context()
					ctx["matched_days"] = matched_days
					subject = frappe.render_template(reminder_tmpl.subject, ctx)
					message = frappe.render_template(reminder_tmpl.response, ctx)

					frappe.sendmail(
						recipients=list(recipients),
						subject=subject,
						message=message,
						now=True
					)
					item.db_set("last_sla_reminder_sent_on", today, update_modified=False)
				except Exception as e:
					frappe.log_error(
						title="Due-date reminder email failed",
						message=f"Content Item {item.name}: {type(e).__name__}",
					)


def is_business_hour(current_hour, start_hour, end_hour):
	return start_hour <= current_hour < end_hour


import io
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter


@frappe.whitelist()
def get_reviewer_users(doctype=None, txt="", searchfield="name", start=0, page_len=20, filters=None):
	"""Filters Reviewer link dropdown to show active System Users. Excludes the assigned writer if provided."""
	_require_assignment_lookup_permission()
	exclude_user = None
	if isinstance(filters, dict):
		exclude_user = filters.get("assigned_to") or filters.get("exclude_user")
	elif isinstance(filters, str):
		try:
			import json
			parsed = json.loads(filters)
			if isinstance(parsed, dict):
				exclude_user = parsed.get("assigned_to") or parsed.get("exclude_user")
		except Exception:
			pass

	conditions = [
		"u.enabled = 1",
		"u.user_type = 'System User'",
		"u.name != 'Administrator'"
	]
	params = []
	if exclude_user:
		conditions.append("u.name != %s")
		params.append(exclude_user)

	conditions.append("(u.name LIKE %s OR u.first_name LIKE %s OR u.last_name LIKE %s)")
	params.extend([f"%{txt}%", f"%{txt}%", f"%{txt}%"])
	params.extend([int(start or 0), int(page_len or 20)])

	where_clause = " AND ".join(conditions)
	return frappe.db.sql(f"""
		SELECT DISTINCT u.name, CONCAT_WS(' ', u.first_name, u.last_name)
		FROM `tabUser` u
		WHERE {where_clause}
		ORDER BY u.name ASC
		LIMIT %s, %s
	""", tuple(params))



@frappe.whitelist()
def get_assigned_to_users(doctype=None, txt="", searchfield="name", start=0, page_len=20, filters=None):
	"""Filters Assigned To link dropdown to show active System Users. Excludes the reviewer if provided."""
	_require_assignment_lookup_permission()
	exclude_user = None
	if isinstance(filters, dict):
		exclude_user = filters.get("reviewer_technical") or filters.get("exclude_user")
	elif isinstance(filters, str):
		try:
			import json
			parsed = json.loads(filters)
			if isinstance(parsed, dict):
				exclude_user = parsed.get("reviewer_technical") or parsed.get("exclude_user")
		except Exception:
			pass

	conditions = ["u.enabled = 1", "u.user_type = 'System User'", "u.name != 'Administrator'"]
	params = []
	if exclude_user:
		conditions.append("u.name != %s")
		params.append(exclude_user)

	conditions.append("(u.name LIKE %s OR u.first_name LIKE %s OR u.last_name LIKE %s)")
	params.extend([f"%{txt}%", f"%{txt}%", f"%{txt}%"])
	params.extend([int(start or 0), int(page_len or 20)])

	where_clause = " AND ".join(conditions)
	return frappe.db.sql(f"""
		SELECT DISTINCT u.name, CONCAT_WS(' ', u.first_name, u.last_name)
		FROM `tabUser` u
		WHERE {where_clause}
		ORDER BY u.name ASC
		LIMIT %s, %s
	""", tuple(params))


def _require_assignment_lookup_permission():
	user = frappe.session.user
	if user == "Administrator":
		return
	if not {"Marketing Lead", "System Manager"}.intersection(frappe.get_roles(user)):
		frappe.throw(
			_("Only Marketing Leads and System Managers can search for Content Item assignees."),
			frappe.PermissionError,
		)


@frappe.whitelist()
def download_content_item_template():
	"""Generates and downloads a standardized Excel template (.xlsx) for bulk Content Item importing."""
	if not frappe.has_permission("Content Item", "create"):
		frappe.throw(_("You do not have permission to import Content Items."), frappe.PermissionError)

	wb = openpyxl.Workbook()
	ws = wb.active
	ws.title = "Content Items"

	# Styles
	header_fill = PatternFill(start_color="4F46E5", end_color="4F46E5", fill_type="solid")
	header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
	center_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
	left_align = Alignment(horizontal="left", vertical="center", wrap_text=True)
	border_thin = Side(style="thin", color="CBD5E1")
	cell_border = Border(left=border_thin, right=border_thin, top=border_thin, bottom=border_thin)

	headers = [
		("Title*", 32, "Required. Title of the content deliverable."),
		("Format*", 18, "Required. Format option (e.g., Blog, Poll, Flowchart, Carousel)."),
		("Description*", 45, "Required. Topic/brief description (max 500 characters)."),
		("Industry Domains", 28, "Optional. One or more domains separated by commas (e.g., HCLS, Fintech)."),
		("Content Calendar", 28, "Optional. Calendar name (e.g., 2026 Marketing Calendar)."),
		("Planned Publish Date*", 22, "YYYY-MM-DD. Target live publishing date."),
		("Due Date*", 20, "YYYY-MM-DD. Writer submission due date."),
		("Assigned To*", 26, "Required. Email of assigned writer/creator."),
		("Reviewer*", 26, "Required. Email of technical reviewer (Must differ from Assigned To)."),
		("Notes", 35, "Optional. Initial notes or drafting pointers.")
	]

	for col_num, (header_text, width, _hint) in enumerate(headers, 1):
		cell = ws.cell(row=1, column=col_num, value=header_text)
		cell.fill = header_fill
		cell.font = header_font
		cell.alignment = center_align
		cell.border = cell_border
		col_letter = get_column_letter(col_num)
		ws.column_dimensions[col_letter].width = width

	# Sample data rows
	formats = frappe.get_all("Content Item Option", filters={"option_type": "Format", "is_active": 1}, pluck="option_label")
	default_format = formats[0] if formats else "Blog"
	domains = frappe.get_all("Content Item Option", filters={"option_type": "Industry Domain", "is_active": 1}, pluck="option_label")
	default_domain = domains[0] if domains else "HCLS"
	active_cal = frappe.get_all("Content Calendar", filters={"status": "Active"}, pluck="name")
	default_cal = active_cal[0] if active_cal else ""

	sample_rows = [
		[
			"Mastering Multi-Cloud Governance in 2026",
			default_format,
			"Comprehensive guide covering enterprise multi-cloud governance and FinOps best practices.",
			default_domain,
			default_cal,
			"2026-09-15",
			"2026-09-01",
			frappe.session.user if frappe.session.user != "Administrator" else "writer@example.com",
			"reviewer@example.com",
			"Include key stats on cloud cost savings."
		],
		[
			"AI In Clinical Trials: Adoption Poll",
			"Poll" if "Poll" in formats else default_format,
			"Interactive survey on clinical trial workflow automation challenges.",
			", ".join(domains[:2]) or default_domain,
			default_cal,
			"2026-09-20",
			"2026-09-10",
			"writer2@example.com",
			"reviewer@example.com",
			"Target 4 distinct choice options."
		]
	]

	sample_font = Font(name="Calibri", size=10)
	for row_idx, row_data in enumerate(sample_rows, 2):
		for col_idx, val in enumerate(row_data, 1):
			c = ws.cell(row=row_idx, column=col_idx, value=val)
			c.font = sample_font
			c.alignment = left_align
			c.border = cell_border

	ws.row_dimensions[1].height = 28
	ws.row_dimensions[2].height = 22
	ws.row_dimensions[3].height = 22

	# Reference sheet for available options
	ws_ref = wb.create_sheet(title="Allowed Options")
	ws_ref.cell(row=1, column=1, value="Active Formats").font = Font(bold=True)
	ws_ref.cell(row=1, column=2, value="Industry Domains").font = Font(bold=True)
	ws_ref.cell(row=1, column=3, value="Active Calendars").font = Font(bold=True)

	for i, f in enumerate(formats, 2):
		ws_ref.cell(row=i, column=1, value=f)
	for i, d in enumerate(domains, 2):
		ws_ref.cell(row=i, column=2, value=d)
	for i, c in enumerate(active_cal, 2):
		ws_ref.cell(row=i, column=3, value=c)

	output = io.BytesIO()
	wb.save(output)
	output.seek(0)

	frappe.response["filename"] = "Content_Item_Import_Template.xlsx"
	frappe.response["filecontent"] = output.getvalue()
	frappe.response["type"] = "binary"


@frappe.whitelist(methods=["POST"])
def save_revision_notes(docname: str, notes: str):
	"""Save the notes from the Request Changes popup. The workflow action itself follows in the form."""
	doc = frappe.get_doc("Content Item", docname)
	doc.check_permission("write")
	if doc.get_user_effective_role() not in ("Reviewer", "Lead"):
		frappe.throw(_("Only the assigned Reviewer or a Marketing Lead can request changes."), frappe.PermissionError)
	if doc.workflow_state != "In Review":
		frappe.throw(_("Changes can only be requested while the item is In Review."))
	notes = (notes or "").strip()
	if not notes:
		frappe.throw(_("Revision notes are required to request changes."), title=_("Revision Notes Required"))
	doc.revision_feedback_notes = notes
	doc.flags.revision_notes_given = True
	doc.save()


@frappe.whitelist(methods=["POST"])
def import_content_items_from_excel(file_url=None, default_calendar=None):
	"""Parses an uploaded .xlsx or .csv spreadsheet and imports Content Items into 'Planned' status."""
	if not frappe.has_permission("Content Item", "create"):
		frappe.throw(_("Only Marketing Leads and Administrators can import Content Items."), frappe.PermissionError)

	if not file_url:
		frappe.throw(_("Please provide an uploaded file URL to import."), frappe.ValidationError)

	from oda_marketing.oda_marketing.file_security import resolve_site_file

	file_doc, file_path = resolve_site_file(file_url, max_bytes=10 * 1024 * 1024)
	if not file_doc or not file_path:
		frappe.throw(_("The uploaded import file could not be found."), frappe.DoesNotExistError)

	import os
	if os.path.splitext(file_path)[1].lower() not in {".csv", ".xlsx"}:
		frappe.throw(_("Only CSV and XLSX import files are supported."), frappe.ValidationError)

	# Determine default calendar fallback from import dialog parameter or first active calendar
	if not default_calendar or not frappe.db.exists("Content Calendar", default_calendar):
		active_cals = frappe.get_all("Content Calendar", filters={"status": "Active"}, limit=1, pluck="name")
		default_calendar = active_cals[0] if active_cals else None

	rows_data = []

	if file_path.endswith(".csv"):
		import csv
		with open(file_path, "r", encoding="utf-8-sig") as f:
			reader = csv.reader(f)
			raw_rows = list(reader)
			if raw_rows:
				header = [str(h).strip().lower().replace("*", "").replace(" ", "_") for h in raw_rows[0]]
				for r in raw_rows[1:]:
					if any(str(c).strip() for c in r):
						rows_data.append(dict(zip(header, [str(c).strip() for c in r])))
	else:
		wb = openpyxl.load_workbook(file_path, data_only=True)
		ws = wb.active
		raw_rows = list(ws.iter_rows(values_only=True))
		if raw_rows:
			raw_header = raw_rows[0]
			header = [str(h).strip().lower().replace("*", "").replace(" ", "_") if h is not None else "" for h in raw_header]
			for r in raw_rows[1:]:
				if any(c is not None and str(c).strip() for c in r):
					row_dict = {}
					for idx, col_name in enumerate(header):
						if col_name and idx < len(r):
							val = r[idx]
							if isinstance(val, (frappe.utils.datetime.date, frappe.utils.datetime.datetime)):
								val = str(val)[:10]
							row_dict[col_name] = str(val).strip() if val is not None else ""
					rows_data.append(row_dict)

	if not rows_data:
		frappe.throw(_("The uploaded file does not contain any valid data rows."), frappe.ValidationError)

	created_items = []
	errors = []

	# Cache active options
	valid_formats = set(frappe.get_all("Content Item Option", filters={"option_type": "Format", "is_active": 1}, pluck="option_label"))
	valid_domains = set(frappe.get_all("Content Item Option", filters={"option_type": "Industry Domain", "is_active": 1}, pluck="option_label"))

	for idx, row in enumerate(rows_data, start=2):
		row_num = idx
		title = row.get("title") or row.get("deliverable_title") or row.get("name")
		content_type = row.get("format") or row.get("content_type") or row.get("type")
		description = row.get("description") or row.get("topic") or row.get("brief")
		industry_domains = split_domains(
			next((row[key] for key in DOMAIN_COLUMNS if row.get(key)), ""), valid_domains
		)
		calendar = row.get("content_calendar") or row.get("calendar") or default_calendar
		planned_pub_date = row.get("planned_publish_date") or row.get("publish_date")
		due_date = row.get("due_date") or row.get("sla_due_date")
		assigned_to = row.get("assigned_to") or row.get("writer") or row.get("author")
		reviewer = row.get("reviewer") or row.get("reviewer_technical") or row.get("technical_reviewer")
		notes = row.get("notes") or row.get("remarks")

		# Validation
		row_errors = []
		if not title:
			row_errors.append("Title is mandatory")
		if not content_type:
			row_errors.append("Format is mandatory")
		elif content_type not in valid_formats:
			# Case-insensitive match check
			matched = next((f for f in valid_formats if f.lower() == content_type.lower()), None)
			if matched:
				content_type = matched
			else:
				row_errors.append(f"Invalid Format '{content_type}'. Allowed: {', '.join(sorted(valid_formats))}")

		if not description:
			row_errors.append("Description is mandatory")
		elif len(description) > 500:
			row_errors.append(f"Description exceeds 500 characters ({len(description)} chars)")

		if not calendar:
			row_errors.append("Content Calendar is required (none specified or found active)")
		elif not frappe.db.exists("Content Calendar", calendar):
			row_errors.append(f"Content Calendar '{calendar}' does not exist")

		# Normalize and parse date fields supporting multiple formats (YYYY-MM-DD, DD-MM-YYYY, DD/MM/YYYY)
		def _parse_date(val):
			if not val:
				return None
			if isinstance(val, (frappe.utils.datetime.date, frappe.utils.datetime.datetime)):
				return str(val)[:10]
			val_str = str(val).strip()
			if not val_str:
				return None
			try:
				return str(getdate(val_str))
			except Exception:
				pass
			import datetime
			for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y/%m/%d", "%m/%d/%Y", "%m-%d-%Y"):
				try:
					return str(datetime.datetime.strptime(val_str, fmt).date())
				except ValueError:
					continue
			return val_str

		parsed_pub_date = _parse_date(planned_pub_date)
		parsed_due_date = _parse_date(due_date)

		if not parsed_pub_date:
			row_errors.append("Planned Publish Date is mandatory")
		else:
			try:
				getdate(parsed_pub_date)
			except Exception:
				row_errors.append(f"Invalid Planned Publish Date '{planned_pub_date}'. Expected format: YYYY-MM-DD or DD-MM-YYYY")

		if not parsed_due_date:
			if parsed_pub_date:
				try:
					parsed_due_date = str(add_days(getdate(parsed_pub_date), -7))
				except Exception:
					row_errors.append("Due Date is mandatory")
			else:
				row_errors.append("Due Date is mandatory")
		else:
			try:
				getdate(parsed_due_date)
			except Exception:
				row_errors.append(f"Invalid Due Date '{due_date}'. Expected format: YYYY-MM-DD or DD-MM-YYYY")

		if not assigned_to:
			row_errors.append("Assigned To writer is mandatory")
		elif not frappe.db.exists("User", assigned_to):
			row_errors.append(f"Assigned To user '{assigned_to}' does not exist")

		if not reviewer:
			row_errors.append("Reviewer is mandatory")
		elif not frappe.db.exists("User", reviewer):
			row_errors.append(f"Reviewer user '{reviewer}' does not exist")

		if assigned_to and reviewer and assigned_to.strip().lower() == reviewer.strip().lower():
			row_errors.append(f"Assigned To and Reviewer cannot be the same user ({assigned_to})")

		if row_errors:
			errors.append({
				"row": row_num,
				"title": title or f"Row {row_num}",
				"errors": row_errors
			})
			continue

		savepoint = "content_item_import_row"
		frappe.db.savepoint(savepoint)
		try:
			doc = frappe.get_doc({
				"doctype": "Content Item",
				"title": title,
				"content_type": content_type,
				"description": description,
				"industry_domains": [{"industry_domain": domain} for domain in industry_domains],
				"content_calendar": calendar,
				"planned_publish_date": parsed_pub_date,
				"due_date": parsed_due_date,
				"assigned_to": assigned_to,
				"reviewer_technical": reviewer,
				"notes": notes or None,
				"status": "Planned",
				"workflow_state": "Planned",
				"risk_flag": "On track",
				"ai_review_status": "Not Started"
			})
			doc.insert(ignore_permissions=True)
			created_items.append({
				"name": doc.name,
				"title": doc.title,
				"assigned_to": doc.assigned_to,
				"status": "Planned"
			})
		except Exception as e:
			frappe.db.rollback(save_point=savepoint)
			errors.append({
				"row": row_num,
				"title": title or f"Row {row_num}",
				"errors": [str(e)]
			})

	return {
		"success": len(created_items) > 0,
		"total_rows": len(rows_data),
		"created_count": len(created_items),
		"error_count": len(errors),
		"created_items": created_items,
		"errors": errors
	}


@frappe.whitelist()
def get_dashboard_metrics(calendar=None, year=None, month=None, format=None, domain=None, risk=None):
	"""Aggregates real-time metrics, KPI numbers, and chart distributions for the Executive Marketing Dashboard."""
	user = frappe.session.user
	roles = frappe.get_roles(user)
	is_lead = user == "Administrator" or "Marketing Lead" in roles or "System Manager" in roles

	if not is_lead:
		frappe.throw(_("Access Restricted: Only Marketing Leads and System Managers can access the Marketing Operations Dashboard."), frappe.PermissionError)

	conditions = []
	params = {}


	# Calendar filter
	if calendar and calendar != "All":
		conditions.append("content_calendar = %(calendar)s")
		params["calendar"] = calendar

	# Year and Month filters on planned_publish_date
	if year and str(year) != "All":
		conditions.append("YEAR(planned_publish_date) = %(year)s")
		params["year"] = int(year)

	if month and str(month) not in ["All", "0", ""]:
		try:
			m_int = int(month)
			conditions.append("MONTH(planned_publish_date) = %(month)s")
			params["month"] = m_int
		except Exception:
			pass

	# Format filter
	if format and format != "All":
		conditions.append("content_type = %(format)s")
		params["format"] = format

	# Industry Domain filter
	if domain and domain != "All":
		conditions.append("""EXISTS (
			SELECT 1 FROM `tabContent Item Domain` d
			WHERE d.parent = `tabContent Item`.name AND d.parenttype = 'Content Item'
			AND d.industry_domain = %(domain)s
		)""")
		params["domain"] = domain

	# Risk Status filter
	if risk and risk != "All":
		conditions.append("risk_flag = %(risk)s")
		params["risk"] = risk

	where_str = ("WHERE " + " AND ".join(conditions)) if conditions else ""

	aggregate = frappe.db.sql(f"""
		SELECT
			COUNT(*) AS total,
			SUM(CASE WHEN COALESCE(NULLIF(workflow_state, ''), NULLIF(status, ''), 'Planned') = 'Planned' THEN 1 ELSE 0 END) AS planned,
			SUM(CASE WHEN COALESCE(NULLIF(workflow_state, ''), NULLIF(status, ''), 'Planned') = 'Briefed' THEN 1 ELSE 0 END) AS briefed,
			SUM(CASE WHEN COALESCE(NULLIF(workflow_state, ''), NULLIF(status, ''), 'Planned') = 'In Progress' THEN 1 ELSE 0 END) AS in_progress,
			SUM(CASE WHEN COALESCE(NULLIF(workflow_state, ''), NULLIF(status, ''), 'Planned') = 'In Review' THEN 1 ELSE 0 END) AS in_review,
			SUM(CASE WHEN COALESCE(NULLIF(workflow_state, ''), NULLIF(status, ''), 'Planned') = 'In Revision' THEN 1 ELSE 0 END) AS in_revision,
			SUM(CASE WHEN COALESCE(NULLIF(workflow_state, ''), NULLIF(status, ''), 'Planned') = 'Approved' THEN 1 ELSE 0 END) AS approved,
			SUM(CASE WHEN COALESCE(NULLIF(workflow_state, ''), NULLIF(status, ''), 'Planned') = 'Published' THEN 1 ELSE 0 END) AS published,
			SUM(CASE WHEN risk_flag = 'Late' THEN 1 ELSE 0 END) AS late_risk,
			AVG(CASE WHEN ai_score > 0 THEN ai_score END) AS avg_ai_score
		FROM `tabContent Item`
		{where_str}
	""", params, as_dict=True)[0]

	counts = {
		key: int(aggregate.get(key) or 0)
		for key in (
			"total", "planned", "briefed", "in_progress", "in_review",
			"in_revision", "approved", "published", "late_risk",
		)
	}
	counts["avg_ai_score"] = round(float(aggregate.get("avg_ai_score") or 0), 1)

	status_dist = {
		"Planned": 0, "Briefed": 0, "In Progress": 0,
		"In Review": 0, "In Revision": 0, "Approved": 0, "Published": 0,
	}
	format_dist = {}
	domain_dist = {}
	risk_dist = {"On track": 0, "At risk": 0, "Late": 0}
	monthly_trend = {m: 0 for m in range(1, 13)}

	def grouped_counts(expression, join=""):
		return frappe.db.sql(
			f"SELECT {expression} AS label, COUNT(*) AS total FROM `tabContent Item` {join} {where_str} GROUP BY label",
			params,
			as_dict=True,
		)

	for row in grouped_counts("COALESCE(NULLIF(workflow_state, ''), NULLIF(status, ''), 'Planned')"):
		status_dist[row.label] = row.total
	for row in grouped_counts("COALESCE(NULLIF(content_type, ''), 'Unassigned')"):
		format_dist[row.label] = row.total
	# An item with several domains counts once in each of them.
	for row in grouped_counts(
		"COALESCE(NULLIF(item_domain.industry_domain, ''), 'General')",
		join="""LEFT JOIN `tabContent Item Domain` item_domain
			ON item_domain.parent = `tabContent Item`.name AND item_domain.parenttype = 'Content Item'""",
	):
		domain_dist[row.label] = row.total
	for row in grouped_counts("COALESCE(NULLIF(risk_flag, ''), 'On track')"):
		risk_dist[row.label] = row.total
	for row in frappe.db.sql(
		f"""
		SELECT MONTH(planned_publish_date) AS month_num, COUNT(*) AS total
		FROM `tabContent Item`
		{where_str}
		AND planned_publish_date IS NOT NULL
		GROUP BY MONTH(planned_publish_date)
		""" if where_str else """
		SELECT MONTH(planned_publish_date) AS month_num, COUNT(*) AS total
		FROM `tabContent Item`
		WHERE planned_publish_date IS NOT NULL
		GROUP BY MONTH(planned_publish_date)
		""",
		params,
		as_dict=True,
	):
		monthly_trend[int(row.month_num)] = row.total

	# Active options for filter dropdowns
	calendars = frappe.get_all("Content Calendar", fields=["name", "status", "from_date", "to_date"], order_by="creation desc")
	formats = frappe.get_all("Content Item Option", filters={"option_type": "Format", "is_active": 1}, pluck="option_label")
	domains = frappe.get_all("Content Item Option", filters={"option_type": "Industry Domain", "is_active": 1}, pluck="option_label")

	month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
	monthly_series = [
		{"month": month_names[m - 1], "month_num": m, "count": monthly_trend[m]}
		for m in range(1, 13)
	]

	return {
		"kpis": counts,
		"status_distribution": status_dist,
		"format_distribution": format_dist,
		"domain_distribution": domain_dist,
		"risk_distribution": risk_dist,
		"monthly_trend": monthly_series,
		"calendars": calendars,
		"formats": formats,
		"domains": domains,
		"is_lead": is_lead
	}



@frappe.whitelist()
def trigger_ai_copilot(docname):
	"""Manual API trigger for Marketing Copilot Review (Writer) via Background Job Enqueueing."""
	if not frappe.db.exists("Content Item", docname):
		frappe.throw(_("Content Item {0} not found.").format(docname), frappe.DoesNotExistError)

	doc = frappe.get_doc("Content Item", docname)
	_validate_ai_copilot_context(doc, "Writer")
	user = (frappe.session.user or "").lower()
	assigned = (doc.assigned_to or "").lower()
	roles = frappe.get_roles(user)
	is_lead = user == "administrator" or "Marketing Lead" in roles or "System Manager" in roles

	# Strict document-level role check: Writer copilot can only be run by the assigned writer or a lead
	if user != assigned and not is_lead:
		frappe.throw(_("Only the assigned writer ({0}) or a Marketing Lead can run Writer Copilot Review.").format(doc.assigned_to), frappe.PermissionError)

	settings = frappe.get_single("Marketing Settings")
	if not getattr(settings, "enable_ai_copilot", 0):
		frappe.throw(
			_("AI Copilot is currently disabled in Marketing Settings. Enable it before triggering a review."),
			frappe.ValidationError
		)

	# Check primary content draft is attached
	if not (doc.content_file_1 or "").strip():
		frappe.throw(
			_("<b>Primary Content Draft</b> is mandatory to run AI Copilot Review. Please attach a draft file first."),
			frappe.ValidationError
		)

	# Validate that at least one Markdown document is attached for Copilot evaluation
	from oda_marketing.oda_marketing.ai_engine.file_extractor import has_markdown_attachment
	if not has_markdown_attachment(doc):
		frappe.throw(
			_("<b>AI Copilot Review requires a Markdown file (.md or .markdown)</b> attached as a deliverable draft to evaluate content copy."),
			frappe.ValidationError
		)

	# Check usage limit for Writer
	max_reviews = int(getattr(settings, "max_writer_copilot_reviews_per_item", 2) or 2)
	current_count = len([r for r in (doc.ai_reviews or []) if r.get("review_type") == "Writer"])
	if current_count >= max_reviews:
		frappe.throw(
			_("Writer Copilot review limit reached ({0}/{1}). No additional AI reviews can be triggered for this item.").format(current_count, max_reviews),
			frappe.ValidationError
		)

	from oda_marketing.oda_marketing.ai_engine.runner import enqueue_ai_review

	enqueue_ai_review(docname, review_type="Writer", requested_by=frappe.session.user)
	return {"queued": True, "docname": docname}

@frappe.whitelist()
def trigger_reviewer_copilot(docname, instructions=None):
	"""Queue a Reviewer-triggered Copilot review with custom instructions."""
	if not frappe.db.exists("Content Item", docname):
		frappe.throw(_("Content Item {0} not found.").format(docname), frappe.DoesNotExistError)

	doc = frappe.get_doc("Content Item", docname)
	_validate_ai_copilot_context(doc, "Reviewer")
	user = (frappe.session.user or "").lower()
	assigned = (doc.assigned_to or "").lower()
	reviewer = (doc.reviewer_technical or "").lower()
	roles = frappe.get_roles(user)
	is_doc_writer = (user == assigned)
	is_lead = user == "administrator" or "Marketing Lead" in roles or "System Manager" in roles

	# The writer on this document must NEVER run the Reviewer Copilot, regardless of global roles
	if is_doc_writer:
		frappe.throw(
			_("As the assigned writer, you cannot run the Reviewer Copilot on your own deliverable. Only the designated Reviewer ({0}) or a non-author Lead can do this.").format(doc.reviewer_technical or "Reviewer"),
			frappe.PermissionError
		)

	# Strict document-level role check: Reviewer copilot can only be run by the assigned reviewer or a lead (who is not the writer)
	if user != reviewer and not is_lead:
		frappe.throw(_("Only the designated Reviewer ({0}) can run Reviewer Copilot Review.").format(doc.reviewer_technical), frappe.PermissionError)

	settings = frappe.get_single("Marketing Settings")
	if not getattr(settings, "enable_ai_copilot", 0):
		frappe.throw(
			_("AI Copilot is currently disabled in Marketing Settings. Enable it before triggering a review."),
			frappe.ValidationError
		)

	# Check primary content draft is attached
	if not (doc.content_file_1 or "").strip():
		frappe.throw(
			_("<b>Primary Content Draft</b> is mandatory to run AI Copilot Review. Please attach a draft file first."),
			frappe.ValidationError
		)

	# Validate that at least one Markdown document is attached for Copilot evaluation
	from oda_marketing.oda_marketing.ai_engine.file_extractor import has_markdown_attachment
	if not has_markdown_attachment(doc):
		frappe.throw(
			_("<b>AI Copilot Review requires a Markdown file (.md or .markdown)</b> attached as a deliverable draft to evaluate content copy."),
			frappe.ValidationError
		)

	# Check usage limit for Reviewer
	max_reviews = int(getattr(settings, "max_reviewer_copilot_reviews_per_item", 2) or 2)
	current_count = len([r for r in (doc.ai_reviews or []) if r.get("review_type") == "Reviewer"])
	if current_count >= max_reviews:
		frappe.throw(
			_("Reviewer Copilot review limit reached ({0}/{1}). No additional AI reviews can be triggered for this item.").format(current_count, max_reviews),
			frappe.ValidationError
		)

	from oda_marketing.oda_marketing.ai_engine.runner import enqueue_ai_review

	if instructions:
		doc.db_set("reviewer_copilot_instructions", instructions, update_modified=False)

	enqueue_ai_review(
		docname,
		review_type="Reviewer",
		reviewer_instructions=instructions,
		requested_by=frappe.session.user,
	)
	return {"queued": True, "docname": docname}


def _validate_ai_copilot_context(doc, review_type):
	if not doc.has_permission("read"):
		frappe.throw(_("You do not have permission to read this Content Item."), frappe.PermissionError)

	state = getattr(doc, "workflow_state", None) or getattr(doc, "status", None) or "Planned"
	allowed_states = {
		"Writer": {"Briefed", "In Progress", "In Revision"},
		"Reviewer": {"In Review"},
	}
	if state not in allowed_states[review_type]:
		frappe.throw(
			_("The {0} Copilot review is not available while the item is in {1}.").format(
				review_type, state
			),
			frappe.PermissionError,
		)


@frappe.whitelist()
def get_ai_copilot_status():
	"""Whitelisted helper to check AI Copilot status without requiring read permission on Marketing Settings DocType."""
	try:
		settings = frappe.get_single("Marketing Settings")
		return {
			"enable_ai_copilot": int(getattr(settings, "enable_ai_copilot", 0) or 0),
			"max_writer_copilot_reviews_per_item": int(getattr(settings, "max_writer_copilot_reviews_per_item", 2) or 2),
			"max_reviewer_copilot_reviews_per_item": int(getattr(settings, "max_reviewer_copilot_reviews_per_item", 2) or 2)
		}
	except Exception:
		return {"enable_ai_copilot": 0, "max_writer_copilot_reviews_per_item": 2, "max_reviewer_copilot_reviews_per_item": 2}
