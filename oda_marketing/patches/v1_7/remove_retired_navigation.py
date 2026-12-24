# Copyright (c) 2026, Optimum Data Analytics and contributors
# For license information, please see license.txt

"""Delete the app's leftover Desktop Icon and Workspace Sidebar records.

Frappe is retiring both DocTypes. The app is reached through its Dock, Sidebar and the
add_to_apps_screen hook. A site still set to the old icon grid keeps its icon.
"""

import frappe

RETIRED = {"Desktop Icon": "Has Role", "Workspace Sidebar": "Workspace Sidebar Item"}


def execute():
	if frappe.db.get_single_value("Desktop Settings", "desktop_page", cache=False) == "Desktop Icons":
		return

	for doctype, child_doctype in RETIRED.items():
		if not frappe.db.table_exists(doctype):
			continue
		filters = {"app": "oda_marketing", "standard": 1}
		for name in frappe.get_all(doctype, filters=filters, pluck="name"):
			# Not delete_doc: in developer mode that also deletes the app's own files.
			if frappe.db.table_exists(child_doctype):
				frappe.db.delete(child_doctype, {"parenttype": doctype, "parent": name})
			frappe.db.delete(doctype, {"name": name})
