# Copyright (c) 2026, Optimum Data Analytics and contributors
# For license information, please see license.txt

"""Selects human-written ODA posts used as style examples.

Examples are read with system rights and sent only to the configured LLM. Users without access to
ODA Style Reference never receive the text.
"""

import frappe

from oda_marketing.oda_marketing.ai_engine.prompts import uses_style_check

MAX_EXAMPLES = 3
MAX_CHARS_PER_EXAMPLE = 6000


def get_style_examples(content_type):
    """Return the newest active, human-written examples for the content type, each length-limited."""
    if not uses_style_check(content_type):
        return []
    rows = frappe.get_all(
        "ODA Style Reference",
        filters={"content_type": content_type, "is_active": 1, "human_written": 1},
        fields=["content"],
        order_by="published_on desc, creation desc",
        limit=MAX_EXAMPLES,
    )
    return [row.content.strip()[:MAX_CHARS_PER_EXAMPLE] for row in rows if (row.content or "").strip()]
