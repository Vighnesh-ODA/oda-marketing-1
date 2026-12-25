# ODA Marketing

Enterprise marketing operations and content governance for **Frappe Framework 16**.

The app manages deliverables from planning through publication using one custom role,
**Marketing Lead**. Writers and reviewers are regular Desk users assigned on each
Content Item; their document-level responsibilities are derived from `assigned_to`
and `reviewer_technical`, not separate database roles.

## Core behavior

- Seven workflow states: `Planned`, `Briefed`, `In Progress`, `In Review`,
  `In Revision`, `Approved`, and `Published`.
- Non-leads cannot see `Planned` items. Assigned writers and reviewers can access
  their items after briefing; format publishers receive access only to their
  `Approved`/`Published` items.
- Writers draft and resubmit; reviewers approve or request changes. A writer cannot
  review or publish their own item. Marketing Leads and System Managers administer
  the workflow. Publishing requires `published_url`.
- `due_date` cannot be later than `planned_publish_date`; changing workflow state
  keeps `status` synchronized with `workflow_state`.
- The hourly scheduler recalculates overdue flags and sends deduplicated due-date
  reminders and overdue emails during configured business hours.
- The AI Copilot runs asynchronously with prompts editable in the Desk and, for blogs, an
  ODA style and tone check.
  `Not Started`, `Queued`, `In Progress`, `Completed`, and `Failed` are informational
  review statuses; a score never blocks or changes workflow state.
- Attachments are resolved through Frappe File records under site file storage and
  are size-limited. Content Items accept only Markdown, images, and web links, from
  the draft fields and the sidebar alike. Import accepts CSV/XLSX File records.
- Dashboard metrics use database aggregations and support calendar, date, format,
  domain, and risk filters.

## AI provider configuration

Configure the provider, endpoint, model, and API-key/endpoint variable names in
**Marketing Settings**. Store secrets in **Env Variable**; secret reads require
DocType read permission. Supported live clients are OpenAI-compatible endpoints
(including configured APIM/NVIDIA NIM endpoints) and Anthropic. Both send
`Authorization: Bearer <key>` and `api-key: <key>`. Unsupported providers fail
explicitly, and a missing key or endpoint never falls back to another vendor.

## Prompts and style references

Marketing Leads edit the system prompts under **Setup > Copilot Prompts**; no new image, restart or code
change is needed. Each format can have its own evaluation criteria. Edits live in the site database, so
they survive a new Docker image. The files in `ai_engine/prompts/` are only the built-in starting text:
`bench migrate` creates missing prompts and updates ones nobody edited, never edited ones. Each review
stores the prompt it used. For the style check, a Marketing Lead adds published, human-written posts
as **ODA Style Reference** records and ticks *Use as Style Example*. The newest three are sent to the
configured AI provider with each review of that format. Without any, the report says style was not checked.

## Install and migrate

```bash
bench get-app https://github.com/kunal07ODA/oda-marketing --branch stage
bench --site marketing.localhost install-app oda_marketing
bench --site marketing.localhost migrate
bench build
bench restart
```

Migrations add fields and apply the forward patch in `patches.txt`. Fixture setup is
additive: it creates missing defaults and does not replace existing workflows,
templates, prompts, boards, dashboards, or sidebar customizations.

## Tests

Run the app suite:

```bash
bench --site marketing.localhost run-tests --app oda_marketing
```

GitHub runs the same suite on every pull request and on each change to `main`, `stage` or a `version-*` branch
(`.github/workflows/ci.yml`). It also reports lint and security-rule findings, which do not fail the run yet.

Focused modules:

```bash
bench --site marketing.localhost run-tests --module oda_marketing.tests.test_demo_script
bench --site marketing.localhost run-tests --module oda_marketing.oda_marketing.tests.test_permissions_and_features
bench --site marketing.localhost run-tests --module oda_marketing.oda_marketing.tests.test_ai_agent
bench --site marketing.localhost run-tests --module oda_marketing.oda_marketing.tests.test_content_item_sla
bench --site marketing.localhost run-tests --module oda_marketing.oda_marketing.tests.test_content_item_guards
bench --site marketing.localhost run-tests --module oda_marketing.oda_marketing.tests.test_ai_prompts_and_style
```

Database tests use Frappe test transactions and generated identities. Do not add
site-wide deletes or explicit commits to test setup.

## Documentation

- [How the app works, in plain language](./app-architecture-and-flow.md)
- [Setup options and AI token use](./setup-options-guide.md)
- [Technical reference](./technical-reference.md)
- [State and AI flow diagram](./FLOW_DIAGRAM.txt)
- [Dashboard guide](./MARKETING_DASHBOARD_GUIDE.md)
- [Development guide](./development-guide.md)
- [Agent memory](./.memory/README.md) and [known gaps](./.memory/GAPS.md)
- [Agent working rules](./instructions/WORKING_RULES.md) and [plan](./instructions/PLAN.md)

## License

Proprietary — Optimum Data Analytics Private Limited © 2026. All rights reserved.

## Docker

`Dockerfile` builds one image with Frappe 16.68.0 and this app; `compose.yaml` runs it with MariaDB
and Redis. The build uses the files in this folder, so check out the branch you want first.

```bash
cp .env.example .env          # then set DB_ROOT_PASSWORD and ADMIN_PASSWORD
docker compose build
docker compose up -d
docker compose logs -f setup-site   # the first start creates the site
```

Open http://localhost:8081 and log in as `Administrator`.

To release a new version, back up, change `IMAGE_TAG`, then build and start again. `setup-site` migrates
the site on every start:

```bash
docker compose exec backend bench --site dev.localhost backup --with-files
docker compose cp backend:/home/frappe/frappe-bench/sites/dev.localhost/private/backups ./backups
docker compose build && docker compose up -d
```

- Data lives in the `sites` and `db-data` volumes. `docker compose down -v` deletes it.
- Keep a copy of `sites/<site>/site_config.json`. Its encryption key is needed to read the saved API keys.
- On a server, set `SITE_NAME`, `SITE_URL` and, behind an HTTPS proxy, `BEHIND_HTTPS_PROXY=on`.
