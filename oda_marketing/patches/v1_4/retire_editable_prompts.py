# Copyright (c) 2026, Optimum Data Analytics and contributors
# For license information, please see license.txt

"""The two-step prompt generator is gone; prompts are now Copilot Prompt records. Keep any prompt stored in Marketing Settings as a
comment on that page, because the next save of a Single drops values of removed fields."""

import frappe
from frappe.utils import escape_html

RETIRED_FIELDS = {
	"subagent_meta_prompt": "Subagent Meta-Prompt Template",
	"evaluator_default_prompt": "Default Evaluator Base Prompt",
}


def execute():
	rows = frappe.db.sql(
		"SELECT field, value FROM `tabSingles` WHERE doctype = 'Marketing Settings' AND field IN %s",
		(tuple(RETIRED_FIELDS),),
		as_dict=True,
	)
	for row in rows:
		if not (row.value or "").strip():
			continue
		frappe.get_doc(
			{
				"doctype": "Comment",
				"comment_type": "Comment",
				"reference_doctype": "Marketing Settings",
				"reference_name": "Marketing Settings",
				"content": (
					f"<p>Retired setting: {RETIRED_FIELDS[row.field]}. No longer used; prompts are now "
					f"edited in Copilot Prompt.</p><pre>{escape_html(row.value)}</pre>"
				),
			}
		).insert(ignore_permissions=True)
	frappe.db.delete("Singles", {"doctype": "Marketing Settings", "field": ("in", list(RETIRED_FIELDS))})

	# "Custom" was selectable but no client ever supported it.
	if frappe.db.get_single_value("Marketing Settings", "ai_provider") == "Custom":
		frappe.db.set_single_value("Marketing Settings", {"ai_provider": "APIM Gateway", "enable_ai_copilot": 0})
