# Plan: gaps and GitHub issues #1-#5

Status on 2026-12-23, branch `feature/audit-fixes-and-ai-prompts`. Gap IDs refer to `.memory/GAPS.md`.

| Phase | Status |
|---|---|
| 0 | Done except `main` (left alone on request); CI lint and security checks only report for now |
| 1, 2, 3, 4 | Done |
| 5 | Built; needs real ODA posts added as ODA Style Reference records (D5) |
| 6 | Not started; needs a search provider and scope (D3, D4) |
| 7 | Done |

D2: prompts are Copilot Prompt records with repo defaults; the patch keeps old prompts as a comment on
Marketing Settings. D1, D3, D4 and D5 are open.

## Phase 0: make the app installable and testable (G1, G2, G17, G18; closes #1)
The Pydantic AI code for #1 is already on `stage`; it just cannot run.
- Declare `pydantic-ai-slim[openai,anthropic]==2.66.0` and `pypdf` in `pyproject.toml`.
  A dry run resolves cleanly against the current env.
- Create a separate test site and record a full-suite baseline.
- Add a GitHub Actions job: lint, install, full suite.
- Stop the importer committing during tests.
- Give `main` the app's history (decision D1) and correct the README install steps.

**Done when** a clean install can import `ai_engine.runner` and the full suite passes in CI.

## Phase 1: integrity, privacy, credentials (G3-G9)
- One server-side table of who may edit which field in which state, based on saved values.
- Decide role from the saved `assigned_to`, so reassigning cannot unlock approval.
- Move AI fields to a higher permlevel for leads; serve writers and reviewers their own
  feedback through one checked method. Test via list, get_value and report queries.
- Missing endpoint raises `LLMConfigError`; never fall back to another vendor.
- Default publisher gets Approved/Published access only.
- Leave Planned items out of writer and reviewer emails.

**Done when** each gap has a test that fails before the fix and passes after.

## Phase 2: functional bugs (G10-G14, G16)
- Treat web links as a labelled reference; do not fetch them.
- Rename the shadowing loop variable.
- Save AI results onto a freshly loaded document so concurrent edits survive.
- Look up File records by URL and attached document.
- Separate reminder and overdue template checks. Remove or implement `Custom`.

## Phase 3: stable system prompt (closes #2; fixes G15)
- Add `ai_engine/prompts/` with a version-controlled base evaluator prompt.
- Remove `prompt_subagent.py` and its LLM call: one call per review instead of two.
- Keep the system prompt fixed. Title, brief, domain and reviewer instructions go in the
  user prompt as data.
- Patch out the two prompt fields in Marketing Settings. If a site has customised them, keep
  a copy first (decision D2).
- Store the prompt name and version on each review row.

## Phase 4: evaluator prompt per content type, blog first (closes #3)
- `prompts/evaluators/blog.md` plus `default.md`, chosen by a small registry on content type.
- Blog criteria: hook, structure, argument and evidence, technical accuracy, audience fit,
  SEO basics, call to action.
- Tests: blog picks the blog prompt, unknown types use the default, and every registered
  file exists. Adding a type means one file and one registry line.

## Phase 5: ODA style and tone checks (closes #5)
- New DocType `ODA Style Reference`: title, URL, text, format, active flag, and a
  human-written confirmation. Leads maintain it; others have no direct read access.
- Send a small set of active examples within a size limit, marked as reference data.
- Add `style_findings` to the output: quote, issue, suggestion. Show it as its own section,
  separate from the score.
- Runs in the writer's Copilot review, before human review. With no examples, say that style
  was not checked.

## Phase 6: online research agent (closes #4)
The app has no blog-writing step, so scope depends on D4. Recommended first version is a
research brief for the writer:
- `Research for Blog` action, run as a background job, for the writer or a lead.
- Search through a provider interface (decision D3).
- Output separates **sourced findings** (claim, URL, publisher, date, retrieved on) from
  **general background** (model-generated, labelled unverified).
- Code drops any finding whose URL was not in the search results.
- On failure or thin results, show "insufficient sources" and no current claims.
- Treat fetched pages as untrusted; block private network addresses.

## Phase 7: cleanup (G19-G23)
Fix docs and rules drift, choose one memory folder, remove dead code, drop the `All` grant,
replace real emails in the sample CSV.

## Order
0 -> 1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7. Phase 4 needs 3, and 5 needs 4. Phase 6 needs only
0 and 1, so it can move earlier.

## Decisions needed
| ID | Question | Recommendation |
|---|---|---|
| D1 | How should `main` get the app? | Repo owner replaces `main` with `stage` history, once |
| D2 | Can admin-editable prompts go away? | Decided 2026-12-23: no. Prompts are edited in the Desk (Copilot Prompt); repo files are defaults |
| D3 | Which search provider and budget for #4? | One your LLM gateway already offers, if any |
| D4 | Should #4 produce a research brief, or also draft the blog? | Brief first |
| D5 | Which human-written ODA blogs may be used for #5, and who maintains them? | 5-10 published posts, owned by a Marketing Lead |
