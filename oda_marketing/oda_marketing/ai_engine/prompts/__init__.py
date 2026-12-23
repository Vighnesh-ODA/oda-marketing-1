# Copyright (c) 2026, Optimum Data Analytics and contributors
# For license information, please see license.txt

"""System prompts for the AI Copilot, edited in the Desk as Copilot Prompt records.

The Markdown files here are the built-in text: setup creates the records from them, and a review
uses them when a record is missing. guard.md is always added last and is not editable, because it
protects scores from instructions hidden in a draft. Item data belongs in the user prompt.
"""

import hashlib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import frappe

PROMPT_DIR = Path(__file__).parent

BASE = "Base Rules"
CRITERIA = "Evaluation Criteria"
STYLE_CHECK = "Style Check"

# (prompt type, Format) -> file with the built-in text. An empty Format means every other format.
BUILTIN_FILES = {
    (BASE, ""): "base.md",
    (CRITERIA, ""): "evaluators/default.md",
    (CRITERIA, "Blog"): "evaluators/blog.md",
    (STYLE_CHECK, ""): "style_check.md",
}
STYLE_CHECKED_BUILTINS = {"Blog"}


@dataclass(frozen=True)
class SystemPrompt:
    evaluator: str
    text: str
    version: str
    """Evaluator name plus a hash of the text, for example "blog@1a2b3c4d5e6f"."""


@lru_cache(maxsize=None)
def _read(relative_path):
    return normalize((PROMPT_DIR / relative_path).read_text(encoding="utf-8"))


def normalize(text):
    return (text or "").replace("\r\n", "\n").strip()


def text_hash(text):
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()


def get_builtin_text(prompt_type, content_type=None):
    """Return the text shipped with the app, or None if there is none for this format."""
    file = BUILTIN_FILES.get((prompt_type, content_type or ""))
    return _read(file) if file else None


def _get_record(prompt_type, content_type=""):
    # `is not set` also matches NULL, which an empty Link may hold.
    return frappe.db.get_value(
        "Copilot Prompt",
        {"prompt_type": prompt_type, "content_type": content_type or ["is", "not set"]},
        ["prompt", "enabled", "check_style"],
        as_dict=True,
    )


def _get_text(prompt_type):
    record = _get_record(prompt_type)
    return normalize(record.prompt if record else "") or get_builtin_text(prompt_type)


def _get_format_criteria(content_type):
    """Return (text, check_style) for a format with its own criteria, otherwise None."""
    content_type = (content_type or "").strip()
    if not content_type:
        return None
    record = _get_record(CRITERIA, content_type)
    if record:
        text = normalize(record.prompt)
        return (text, bool(record.check_style)) if record.enabled and text else None
    text = get_builtin_text(CRITERIA, content_type)
    return (text, content_type in STYLE_CHECKED_BUILTINS) if text else None


def uses_style_check(content_type):
    criteria = _get_format_criteria(content_type)
    return bool(criteria and criteria[1])


def get_system_prompt(content_type, with_style_check=False):
    criteria = _get_format_criteria(content_type)
    evaluator = frappe.scrub(content_type.strip())[:100] if criteria else "default"
    parts = [_get_text(BASE), criteria[0] if criteria else _get_text(CRITERIA)]
    if with_style_check:
        parts.append(_get_text(STYLE_CHECK))
    parts.append(_read("guard.md"))
    text = "\n\n".join(parts) + "\n"
    return SystemPrompt(evaluator=evaluator, text=text, version=f"{evaluator}@{text_hash(text)[:12]}")
