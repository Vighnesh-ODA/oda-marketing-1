# ODA Marketing - Coding Standards & Architectural Invariants

## 1. Single App Role Paradigm
* The app strictly defines **one custom role**: **`Marketing Lead`** (`desk_access: 1`).
* Do **not** create or reference database roles like `Content Writer` or `Technical Reviewer`.
* Document-level writer and reviewer roles are derived dynamically at runtime from `doc.assigned_to` and `doc.reviewer_technical`.
* All regular writers and reviewers hold the standard Frappe **`Desk User`** role.

## 2. Dynamic Document Permissions & Invariants
* **Planned-State Privacy:** Non-leads (`assigned_to` and `reviewer_technical`) cannot view deliverables in `Planned` state. Items only become visible once moved to `Briefed` or `In Progress`.
* **Anti-Self-Review Rule:** `assigned_to` and `reviewer_technical` cannot be the same user. If a `Marketing Lead` is listed as `assigned_to`, their lead authority on that document is revoked—they act strictly as a Writer and cannot approve their own item.
* **Attachment & Note Locking:** Writers cannot modify attachments (`content_file_1`, `content_file_2`, `content_file_3`) or `notes` except in `In Progress` and `In Revision`. `EDITABLE_FIELDS` in `content_item.py` is the single source for these rules.
* **Revision Notes:** `In Review` to `In Revision` needs notes given in the current round, on every route (form, list, Kanban, API). `stamp_revision_notes` tracks this in the hidden `revision_notes_given_on`; the form asks for them in the Request Changes popup.
* **Attachment File Format Restrictions:** Attachment fields (`content_file_1`, `content_file_2`, `content_file_3`) strictly accept **Markdown (.md, .markdown)**, **Images (.png, .svg, .jpeg, .jpg, .webp, .gif)**, or **Web URLs (http/https)**. PDF, DOCX, and other binary formats are restricted. The same rule covers every File attached to a Content Item (sidebar, drag and drop, API) through the `File` validate hook in `file_security.py`; keep its list in sync with `ALLOWED_FILE_TYPES` in `content_item.js`.
* **Due Date Lock:** Due Date is restricted to Marketing Leads. Content Writers cannot edit or update `due_date`.

## 3. Frappe Workflow Invariants
* **Concrete Role Bindings:** When defining workflow states (`allow_edit`) and transitions (`allowed`), always use concrete database roles (`Desk User`, `Marketing Lead`, `System Manager`). Never use the pseudo-role `"All"`.
* **Custom DocPerm Gotcha:** Frappe ignores `content_item.json` permissions if any `Custom DocPerm` exists for that DocType. Setup does not remove these records, so check for them when permissions look wrong.

## 4. AI Copilot Standards
* **Dual Header Interoperability:** All external LLM requests must include both `Authorization: Bearer <key>` and `api-key: <key>` to support NVIDIA NIM, OpenAI, Azure APIM, Anthropic, and custom gateways.
* **Informational & Non-Blocking:** AI reviews are strictly optional and must never block or auto-transition workflow states.
* **Fallback Heuristics:** Always maintain deterministic fallback heuristics to handle socket timeouts and external network disconnects gracefully.

## 5. Agent Memory Maintenance
* Any AI agent making schema, functional, or architectural changes **must** update the memory files in `.memory/` and the root `FLOW_DIAGRAM.txt`.
