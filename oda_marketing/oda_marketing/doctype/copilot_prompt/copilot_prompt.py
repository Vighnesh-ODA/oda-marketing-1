# Copyright (c) 2026, Optimum Data Analytics and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from oda_marketing.oda_marketing.ai_engine import prompts

MAX_PROMPT_CHARS = 20000


class CopilotPrompt(Document):
	def autoname(self):
		if self.prompt_type == prompts.CRITERIA:
			self.name = f"{self.prompt_type}: {self.content_type or 'Default'}"
		else:
			self.name = self.prompt_type

	def validate(self):
		if self.prompt_type != prompts.CRITERIA:
			self.content_type = None
		if not self.content_type:
			self.enabled = 1
			self.check_style = 0

		self.prompt = prompts.normalize(self.prompt)
		if not self.prompt:
			frappe.throw(_("Prompt cannot be empty."))
		if len(self.prompt) > MAX_PROMPT_CHARS:
			frappe.throw(_("Prompt cannot be longer than {0} characters.").format(MAX_PROMPT_CHARS))

		builtin = prompts.get_builtin_text(self.prompt_type, self.content_type)
		if builtin == self.prompt:
			# Lets setup recognise text nobody edited and update it with the app.
			self.builtin_hash = prompts.text_hash(builtin)

	@frappe.whitelist()
	def get_builtin_text(self):
		self.check_permission("write")
		return prompts.get_builtin_text(self.prompt_type, self.content_type)
