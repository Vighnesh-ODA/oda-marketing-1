# Copyright (c) 2026, Optimum Data Analytics and contributors
# For license information, please see license.txt

import json

import frappe
from frappe.desk.doctype.dashboard_chart.dashboard_chart import get as get_chart

from oda_marketing.oda_marketing.ai_engine.runner import run_ai_review
from oda_marketing.oda_marketing.doctype.content_item.content_item import (
	get_dashboard_metrics,
	split_domains,
)
from oda_marketing.oda_marketing.tests.test_ai_agent import _NOTES, _payload
from oda_marketing.oda_marketing.tests.test_content_item_guards import GuardTestCase as _Base
from oda_marketing.patches.v1_6.multiple_industry_domains import execute as migrate_domains
from oda_marketing.tests.test_demo_script import TEST_LEAD, TEST_WRITER

GuardTestCase = _Base
del _Base


def domains(*names):
	return [{"industry_domain": name} for name in names]


def names(doc):
	return [row.industry_domain for row in doc.industry_domains]


class TestIndustryDomains(GuardTestCase):
	def setUp(self):
		super().setUp()
		for label in ("Fintech", "HCLS", "Agriculture"):
			if not frappe.db.exists("Content Item Option", label):
				frappe.get_doc(
					{"doctype": "Content Item Option", "option_type": "Industry Domain", "option_label": label}
				).insert(ignore_permissions=True)

	def test_several_domains_are_saved_without_duplicates(self):
		item = self.item(industry_domains=domains("HCLS", "Fintech", "HCLS"))
		self.assertEqual(names(frappe.get_doc("Content Item", item.name)), ["HCLS", "Fintech"])

	def test_domains_are_locked_for_writers(self):
		item = self.item(industry_domains=domains("HCLS", "Fintech"))
		self.assert_blocked(TEST_WRITER, item, industry_domains=domains("HCLS"))
		self.save_as(TEST_WRITER, item, content_file_1="/files/b.md")
		self.assertEqual(names(self.save_as(TEST_LEAD, item, industry_domains=domains("Agriculture"))), ["Agriculture"])

	def test_spreadsheet_cell_is_split(self):
		valid = {"HCLS", "Fintech", "Oil, Gas"}
		self.assertEqual(split_domains("hcls; Fintech, HCLS", valid), ["HCLS", "Fintech"])
		self.assertEqual(split_domains("Oil, gas", valid), ["Oil, Gas"])
		self.assertEqual(split_domains(None, valid), [])

	def test_dashboard_counts_an_item_in_each_domain_but_once_in_total(self):
		before = get_dashboard_metrics()
		self.item(industry_domains=domains("HCLS", "Fintech"))
		after = get_dashboard_metrics()
		self.assertEqual(after["kpis"]["total"], before["kpis"]["total"] + 1)
		for name in ("HCLS", "Fintech"):
			self.assertEqual(
				after["domain_distribution"][name], before["domain_distribution"].get(name, 0) + 1
			)
			totals = [d["domain_distribution"].get(name, 0) for d in (after, get_dashboard_metrics(domain=name))]
			self.assertEqual(totals[0], totals[1])
		self.item(industry_domains=[])
		self.assertGreaterEqual(get_dashboard_metrics()["domain_distribution"]["General"], 1)

	def test_all_domains_reach_the_model(self):
		from oda_marketing.oda_marketing.ai_engine import evaluator_agent

		item = self.item(industry_domains=domains("HCLS", "Fintech"), notes=_NOTES)
		seen = []
		original = evaluator_agent.build_user_prompt

		def capture(*args, **kwargs):
			seen.append(original(*args, **kwargs))
			return seen[-1]

		from unittest.mock import patch

		from oda_marketing.oda_marketing.tests.test_ai_agent import _stub

		with _stub(json.dumps(_payload())), patch.object(evaluator_agent, "build_user_prompt", capture):
			run_ai_review(item.name)
		self.assertIn("Practice Areas: HCLS, Fintech", seen[0])
		self.assertEqual(names(frappe.get_doc("Content Item", item.name)), ["HCLS", "Fintech"])

	def test_domain_chart_follows_item_visibility(self):
		self.item("Planned", industry_domains=domains("Agriculture"))
		visible = self.item("In Progress", industry_domains=domains("HCLS"))

		def rows(user):
			frappe.set_user(user)
			try:
				return frappe.get_list(
					"Content Item Domain", fields=["parent"], parent_doctype="Content Item", limit=0, pluck="parent"
				)
			finally:
				frappe.set_user("Administrator")

		writer_items = set(rows(TEST_WRITER))
		self.assertIn(visible.name, writer_items)
		states = frappe.get_all("Content Item", filters={"name": ["in", list(writer_items)]}, pluck="workflow_state")
		self.assertNotIn("Planned", states)
		self.assertGreater(len(set(rows(TEST_LEAD))), len(writer_items))
		chart = get_chart(chart_name="Content Items by Domain", refresh=1)
		self.assertIn("Agriculture", chart["labels"])
