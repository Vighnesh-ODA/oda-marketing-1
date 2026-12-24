# Working rules for agents

`AGENTS.md` and `rules/coding_standards.md` take precedence over this file.

1. Start with `.memory/README.md`, `.memory/GAPS.md` and `instructions/PLAN.md`.
2. Branch from `stage`, one branch per plan phase. Commit, push or comment on issues only
   when the user asks.
3. Client scripts are not a security boundary. Put each rule in Python and test it as a real
   non-lead user, not as Administrator.
4. When checking who may change a document, use the saved values (`get_doc_before_save()`),
   not the incoming ones.
5. Schema or stored-data changes need a forward patch listed in `patches.txt`.
6. Do not run DB-writing tests on `marketing.localhost`. Use a separate test site.
   DB-free classes: `TestEvaluationResultSchema`, `TestAgentFactory`, `TestDraftGuardAndLog`,
   `TestContentItemSLA`.
7. Run independent test modules in parallel only if they do not write to the same site.
8. Never log prompts, drafts, keys, endpoints or provider error bodies.
9. A failed AI call must never produce a score.
10. Outside developer mode Frappe caches form scripts (`content_item.js`) in Redis. After changing
    one, tell the user to run `bench migrate` or `bench clear-cache`; a restart is not enough.
11. After a change, update `.memory/`, `FLOW_DIAGRAM.txt` and the status in `GAPS.md`.
