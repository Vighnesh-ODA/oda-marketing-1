# Copyright (c) 2026, Optimum Data Analytics and contributors
# For license information, please see license.txt

"""Industry Domain became a multi-select: copy each item's single value into the new table. The old
column stays in the database, unused, as Frappe does for removed fields."""

import frappe


def execute():
	columns = frappe.db.get_table_columns("Content Item")
	# practice_area is the name used before v1_2
	old = next((column for column in ("industry_domain", "practice_area") if column in columns), None)
	if old:
		rows = frappe.db.sql(
			f"""
			SELECT item.name, item.`{old}` AS domain FROM `tabContent Item` item
			WHERE IFNULL(item.`{old}`, '') != '' AND NOT EXISTS (
				SELECT 1 FROM `tabContent Item Domain` d
				WHERE d.parent = item.name AND d.parenttype = 'Content Item'
			)
			""",
			as_dict=True,
		)
		for row in rows:
			frappe.get_doc({
				"doctype": "Content Item Domain",
				"parent": row.name,
				"parenttype": "Content Item",
				"parentfield": "industry_domains",
				"idx": 1,
				"industry_domain": row.domain,
			}).db_insert()

	for chart in frappe.get_all(
		"Dashboard Chart",
		filters={"document_type": "Content Item", "chart_type": "Group By", "group_by_based_on": "industry_domain"},
		pluck="name",
	):
		frappe.db.set_value(
			"Dashboard Chart",
			chart,
			{"document_type": "Content Item Domain", "parent_document_type": "Content Item"},
		)
