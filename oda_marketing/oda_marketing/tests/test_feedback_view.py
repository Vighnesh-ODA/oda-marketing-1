# Copyright (c) 2026, Optimum Data Analytics and contributors
# For license information, please see license.txt

import unittest

import frappe

from oda_marketing.oda_marketing.ai_engine.evaluator_agent import build_feedback_markdown
from oda_marketing.oda_marketing.ai_engine.feedback_view import SECTIONS, build_report, markdown_to_safe_html
from oda_marketing.oda_marketing.ai_engine.schemas import EvaluationResult
from oda_marketing.oda_marketing.tests.test_ai_agent import _payload
from oda_marketing.oda_marketing.tests.test_content_item_guards import GuardTestCase as _Base
from oda_marketing.tests.test_demo_script import TEST_LEAD

GuardTestCase = _Base
del _Base


class TestReportParts(unittest.TestCase):
	def test_report_written_by_the_app_is_fully_recognised(self):
		result = EvaluationResult(**_payload(
			overall_score=18,
			technical_accuracy_score=22,
			clarity_score=28,
			structure_score=12,
			key_strengths=["Clear **headings**"],
			critical_flaws=["Wrong domain"],
			actionable_feedback="## What to fix\n1. **Rewrite** it.\n\n#### Key Strengths Identified:\nmore",
		))
		report = build_report(build_feedback_markdown(result, 80, style_status="missing"), 18, "Revision Required")
		*others, _rationale = [title for title, _tone in SECTIONS.values()]
		self.assertEqual([s["title"] for s in report["sections"]], ["Summary", *others])
		self.assertEqual([s["value"] for s in report["sub_scores"]], [22, 28, 12])
		self.assertEqual(report["threshold"], 80)
		html = "".join(s["html"] for s in report["sections"])
		for part in ("<strong>headings</strong>", "<li>", "<h5>What to fix</h5>"):
			self.assertIn(part, html)
		for source in ("**", "####", "REJECT"):
			self.assertNotIn(source, html)

	def test_long_rationale_of_an_older_review_is_collapsed_at_the_end(self):
		result = EvaluationResult(**_payload(key_strengths=["Clear"], actionable_feedback="Long text. " * 100))
		sections = build_report(build_feedback_markdown(result, 80))["sections"]
		self.assertEqual([(s["title"], s["collapsed"]) for s in sections], [("Strengths", False), ("Detailed Feedback", True)])

	def test_unknown_text_is_kept(self):
		self.assertIsNone(build_report("  "))
		self.assertIn("Plain old feedback", build_report("Plain old feedback")["sections"][0]["html"])
		self.assertIn("truncated", build_report("- Note: the draft was truncated to 9 characters.")["sections"][0]["html"])

	def test_model_output_cannot_inject_html(self):
		html = markdown_to_safe_html(
			"<img src=x onerror=alert(1)> <script>alert(1)</script> [a](javascript:alert(1)) "
			"![track](https://evil.test/x.png) [ok](https://example.com/\" onclick=\"x)"
		)
		for bad in ("<img", "<script", "javascript:", "evil.test", ' onclick="'):
			self.assertNotIn(bad, html)


class TestReportPayload(GuardTestCase):
	def test_lead_gets_the_latest_report_per_role_and_the_history(self):
		item = self.item()
		for review_type, text in (("Writer", "OLD"), ("Writer", "**NEW**"), ("Reviewer", "REVIEW")):
			item.append("ai_reviews", {"review_type": review_type, "score": 70, "status": "Revision Required", "feedback": text})
		frappe.set_user(TEST_LEAD)
		item.run_method("onload")
		reports = item.get_onload("copilot_reports")
		self.assertEqual([r["review_type"] for r in reports], ["Writer", "Reviewer"])
		self.assertIn("<strong>NEW</strong>", reports[0]["sections"][0]["html"])
