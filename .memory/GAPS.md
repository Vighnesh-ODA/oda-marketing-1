# Known gaps

Audit of `stage` at `371efde`, 2026-12-23. **Reproduced** = shown by running the code in a
read-only DB session. **Read** = found by reading the code, not run. Update the status here
when a gap is fixed.

**Status, 2026-12-23, branch `feature/audit-fixes-and-ai-prompts` (uncommitted):** G1, G3-G16 and G18-G21
and G23 are fixed. Still open: G2 (`main`, left alone on request; README now installs from `stage`),
and G24. G17: tests added, and `.github/workflows/ci.yml` runs them; its lint and security-rule checks
only report until the existing findings are cleared. G22 is fixed too (dead `desktop.py`/`config` files removed).
The tables describe the state before the fixes.

## P0: broken now
| ID | Gap | Where | Evidence |
|---|---|---|---|
| G1 | `pydantic_ai` is not installed in the bench env and is not declared in `pyproject.toml`. The Copilot and the hourly stale-review job cannot import. | `pyproject.toml` | Reproduced |
| G2 | `main` holds only a README and has no common history with `stage`; README tells people to install from `main`, using a different repo URL. A normal `stage` -> `main` PR is not possible. | git, `README.md` | Reproduced |

## P1: workflow integrity, privacy, credentials
| ID | Gap | Where | Evidence |
|---|---|---|---|
| G3 | The writer can replace the draft in In Review, Approved and Published. | `content_item.py` `validate_writer_readonly_before_inprogress` | Reproduced |
| G4 | The writer can change `published_url`, `risk_flag` and `revision_feedback_notes` through the API (read-only in the form only). | `validate_metadata_edit_permissions` | Reproduced |
| G5 | A Lead who is the writer can reassign the item and approve it in one save: checks use the new `assigned_to`, not the saved one. | `get_user_effective_role`, `validate_workflow_transition_permissions` | Reproduced |
| G6 | AI fields are all permlevel 0, so list queries can return the other role's feedback, reviewer instructions, prompt and job token. | `content_item.json`, `as_dict` | Read (permlevels confirmed) |
| G7 | If the endpoint variable does not resolve, the provider key is sent to `https://api.openai.com/v1`, even for Anthropic or APIM. | `key_manager.py` `get_llm_config` | Reproduced (config output) |
| G8 | The default publisher gets full lead access, including delete and Planned items, whatever their roles. | `permissions.py` | Reproduced |
| G9 | Reminder and overdue emails include Planned items, telling writers about items they may not see yet. | `send_overdue_sla_notifications` | Read |

## P2: functional bugs
| ID | Gap | Where | Evidence |
|---|---|---|---|
| G10 | A web link as supporting asset is allowed by validation but makes every Copilot review fail. | `file_extractor.py` `extract_file_content` | Reproduced |
| G11 | Template download without permission raises `UnboundLocalError`: the loop variable `_` shadows the translate function. | `download_content_item_template` | Reproduced |
| G12 | If someone saves the item while the LLM call runs, the final `doc.save` should hit a timestamp conflict and lose the paid result. | `runner.py` `run_ai_review` | Read |
| G13 | Two File records can share a `file_url`; the lookup takes any one, so a valid attachment can be refused as "not attached". | `file_security.py` | Read |
| G14 | No overdue template means due-date reminders are skipped too. | `send_overdue_sla_notifications` | Read |
| G15 | A custom evaluator prompt containing JSON braces is silently discarded. | `prompt_subagent.py` | Reproduced |
| G16 | Provider `Custom` can be selected but always fails. | `marketing_settings.json`, `agent_factory.py` | Read |

## P3: tests, tooling, docs
| ID | Gap |
|---|---|
| G17 | No CI. No test covers G3-G16. |
| G18 | The import API commits unconditionally, so its test leaves rows behind on the site. |
| G19 | README links five `memory/*.md` files that are git-ignored. |
| G20 | `rules/coding_standards.md` says setup removes stale `Custom DocPerm` records; it does not. |
| G21 | `content_item.json` grants the `All` role read, write and export; the hooks narrow it, but `Desk User` is enough. |
| G22 | `patches/v1_2` has no `__init__.py`; `before_workflow_action` and duplicate `desktop.py` files are dead code. |
| G23 | `content_items_import.csv` has work email addresses committed. |
| G24 | The workflow state Approved has `allow_edit` = Marketing Lead, so the form should be read-only there for a non-Lead format publisher, who must enter `published_url` to publish. The server allows it. Not checked in a browser. |
| G25 | Fixed 2026-12-23: octicons, `/app` routes, old Workspace Sidebar, invalid workspace options and dashboard CSS that restyled Frappe's own `.btn-reset` did not match Frappe 16.68. |
| G26 | Fixed 2026-12-24: the sidebar, drag and drop and the API could attach any file type to a Content Item; only the three draft fields were checked. |
| G27 | Open, confirmed 2026-12-24: a writer can delete the draft File from the sidebar while the item is In Review. The field lock does not cover File deletion; needs an `on_trash` hook on File. |
| G28 | Fixed 2026-12-24: saving a reviewed item from the form failed with "managed by the Copilot", because datetimes sent back as text were compared with datetime objects. Tests that call `doc.save()` directly miss this; use the JSON round trip in `TestSavingAfterAReview`. |
| G29 | Fixed 2026-12-24: leftover records in the retired `Desktop Icon` and `Workspace Sidebar` DocTypes (see `frappe/desk/RETIRING.md`). `oda_marketing/desktop_icon/` stays only for sites still on the icon grid; delete it when Frappe removes the grid. |
| G30 | Fixed 2026-12-24: the Marketing Dashboard used the deprecated `frappe.Chart`; it now uses `frappe.ui.chart` with the native (not legacy) config. Charts render in a shadow root, so page CSS cannot style them. |
| G31 | Fixed 2026-12-24: "Resubmit Draft" failed for the writer when reviewer Copilot instructions existed. Workflow actions reload the stored document, form saves send the masked one: a guard must accept both as unchanged. |
