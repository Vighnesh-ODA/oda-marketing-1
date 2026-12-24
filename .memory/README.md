# Agent memory: ODA Marketing

Read this first, then `GAPS.md`. Working rules are in `../instructions/WORKING_RULES.md`
and the active plan is `../instructions/PLAN.md`. Facts below were checked on 2026-12-23
against `371efde` plus the changes on `feature/audit-fixes-and-ai-prompts`; re-check what may have moved.

## What the app is
Frappe 16 app that takes marketing deliverables from Planned to Published, with an optional
AI Copilot that scores Markdown drafts. The AI is informational and never moves workflow state.

## Where things live
| Area | Path |
|---|---|
| Workflow, permissions checks, SLA job, importer, dashboard API, AI triggers | `oda_marketing/oda_marketing/doctype/content_item/content_item.py` |
| List/document permission hooks | `oda_marketing/permissions.py` |
| AI pipeline | `oda_marketing/oda_marketing/ai_engine/` |
| Default records created after install/migrate | `oda_marketing/setup_fixtures.py` |
| Scheduler and hooks | `oda_marketing/hooks.py` |

AI call path: `trigger_ai_copilot` / `trigger_reviewer_copilot` -> `runner.enqueue_ai_review`
-> worker `run_ai_review` -> `prompts.get_system_prompt` + `style_corpus` -> `evaluator_agent` (one LLM call).

## Facts that are easy to get wrong
- Frappe does not enforce a workflow state's `allow_edit` on the server. Field locks by state
  live in `EDITABLE_FIELDS` / `LOCKED_FIELDS` in `content_item.py`; a new sensitive field goes there.
- Frappe 16 never calls a `before_workflow_action` method; use `validate_workflow_transition_permissions`.
- AI fields are permlevel 1 (Leads). Frappe deletes those attributes before `as_dict`, so read them with
  `self.get()`. Writers and reviewers get their own feedback from `onload`. Save AI results with
  `ignore_version=True`: version history is readable by anyone who can open the item.
- `Content Item.industry_domains` is a Table MultiSelect (child `Content Item Domain`); the old single
  `industry_domain` column is unused. Child rows have their own permission query hook.
- Copilot reports are stored as Markdown (`build_feedback_markdown`) and shown through
  `ai_engine/feedback_view.py`, which parses and sanitises them. Change headings in both places. A short rationale is shown first as
  the summary; a long one (older reviews) is collapsed. Length limits and the rule to ignore links
  and images are in `prompts/base.md`, so Leads can edit them.
- `Dockerfile` and `compose.yaml` use `frappe/build` and `frappe/base` tags. Built assets sit outside the
  `sites` volume and are symlinked in. `setup-site` creates or migrates the site on each start.
- Icons are Lucide names (`calendar`), never octicons. Desk routes start with `/desk`.
- The app menu is shipped as standard files: `oda_marketing/oda_marketing/sidebar/` and `oda_marketing/dock/`.
  Frappe 16.68 ignores `Workspace Sidebar`. Bump `modified` in a JSON file or migrate skips it.
- Page CSS stays loaded after leaving the page: prefix rules with `.marketing-dashboard-wrapper`.
- Prompts are edited in the Desk (Copilot Prompt), because the app ships baked into a Docker image and
  the repo cannot be changed per edit. `ai_engine/prompts/*.md` are defaults; `setup_copilot_prompts` updates
  only records whose text still matches `builtin_hash`. `guard.md` is always appended and not editable.
- Declare dependencies in `pyproject.toml`; bench did not install from `requirements.txt`.
- The app reviews drafts. It has no blog-writing step today (matters for issue #4).

## Environment
- Repo `kunal07ODA/oda-marketing`, git remote named `upstream`, working branch `stage`.
- `main` contains only a README and shares no history with `stage`.
- Dev site `marketing.localhost` does not have `allow_tests` set.
- `memory/` is git-ignored; use `.memory/`.
- The DB suite was run on a throwaway site with its own MariaDB, Redis and sites folder, not the dev site.
