# Copyright (c) 2026, Optimum Data Analytics and contributors
# For license information, please see license.txt

"""Point the app's existing Desktop Icon at /desk. Frappe only re-imports icon files on sites that use
the icon grid, so a site showing the Apps page would keep the old /app link."""

import frappe


def execute():
	if not frappe.db.table_exists("Desktop Icon"):
		return
	frappe.db.set_value(
		"Desktop Icon",
		{"app": "oda_marketing", "link": "/app/oda-marketing"},
		{"link": "/desk/oda-marketing", "link_type": "External"},
	)
