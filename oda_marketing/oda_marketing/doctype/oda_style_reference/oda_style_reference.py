# Copyright (c) 2026, Optimum Data Analytics and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

MIN_CONTENT_CHARS = 500


class ODAStyleReference(Document):
	def validate(self):
		if not self.is_active:
			return
		if not self.human_written:
			frappe.throw(_("Only posts confirmed as written by a person can be active style references."))
		if len((self.content or "").strip()) < MIN_CONTENT_CHARS:
			frappe.throw(
				_("An active style reference needs at least {0} characters of text.").format(MIN_CONTENT_CHARS)
			)
