# Copyright (c) 2026, Optimum Data Analytics and contributors
# For license information, please see license.txt

"""Turns a stored Copilot report (Markdown from build_feedback_markdown) into safe parts for the form.

The text comes from an LLM that has read an untrusted draft: raw HTML is escaped, and only simple
formatting tags survive. Images are dropped, because loading one could send data to another site.
"""

import re

import markdown2
import nh3

ALLOWED_TAGS = {
    "a", "blockquote", "br", "code", "em", "h5", "hr", "li", "ol", "p", "pre", "strong",
    "table", "tbody", "td", "th", "thead", "tr", "ul",
}
RATIONALE = "Evaluator Rationale"
# A rationale up to this length is shown first, as the summary. Longer ones are collapsed at the end.
MAX_SUMMARY_CHARS = 600
# Sections written by the app, with the heading and tone shown in the form
SECTIONS = {
    "Key Strengths Identified": ("Strengths", "green"),
    "Recommended Improvements / Revision Items": ("What to Improve", "orange"),
    "ODA Style & Tone": ("ODA Style and Tone", "blue"),
    "Evaluator Rationale & Verdict": ("Detailed Feedback", "gray"),
}

_SECTION_RE = re.compile(r"^#### (.+?):?\s*$")
_SUB_SCORE_RE = re.compile(r"^- (Technical accuracy|Clarity|Structure): (\d{1,3})%\s*$")
_THRESHOLD_RE = re.compile(r"^- \*\*Verdict\*\*:.*?(\d{1,3})%")
_DUPLICATE_LINE_RE = re.compile(r"^(### AI Copilot Evaluation Report|- \*\*Overall Quality Score\*\*:.*)\s*$")


def markdown_to_safe_html(text):
    html = markdown2.markdown(text or "", safe_mode="escape", extras=["tables", "fenced-code-blocks", "cuddled-lists"])
    html = re.sub(r"<(/?)h[1-6][^>]*>", r"<\1h5>", html)
    return nh3.clean(
        html,
        tags=ALLOWED_TAGS,
        attributes={"a": {"href"}},
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer nofollow",
        set_tag_attribute_values={"a": {"target": "_blank"}},
    ).strip()


def build_report(feedback, score=None, verdict=None):
    """Return the report parts, or None without feedback. Unrecognised text is kept as a section."""
    if not (feedback or "").strip():
        return None

    sub_scores, threshold = [], None
    sections = [["", []]]
    in_rationale = False
    for line in feedback.replace("\r\n", "\n").split("\n"):
        heading = None if in_rationale else _SECTION_RE.match(line)
        if heading and heading[1] in SECTIONS:
            sections.append([heading[1], []])
            in_rationale = heading[1].startswith(RATIONALE)
            continue
        if len(sections) == 1:
            if match := _SUB_SCORE_RE.match(line):
                sub_scores.append({"label": match[1], "value": min(int(match[2]), 100)})
                continue
            if match := _THRESHOLD_RE.match(line):
                threshold = int(match[1])
                continue
            if _DUPLICATE_LINE_RE.match(line):
                continue
        sections[-1][1].append(line)

    rendered = []
    for name, lines in sections:
        text = "\n".join(lines).strip()
        if text:
            title, tone = SECTIONS.get(name, ("", "gray"))
            section = {"title": title, "tone": tone, "html": markdown_to_safe_html(text), "collapsed": False}
            if not name.startswith(RATIONALE):
                rendered.append(section)
            elif len(text) <= MAX_SUMMARY_CHARS:
                rendered.insert(0, {**section, "title": "Summary"})
            else:
                rendered.append({**section, "collapsed": True})
    return {
        "score": score,
        "verdict": verdict,
        "threshold": threshold,
        "sub_scores": sub_scores,
        "sections": rendered,
    }
