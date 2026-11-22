# External team integration

Deadline: Friday, 20 November 2026. The freeze ends only after explicit customer approval following integration, never automatically by calendar date. The team controls its own repositories and branches; Codex must not manage them.

| External task | Reserved files under src/appscout | Integration contract |
| --- | --- | --- |
| Name/domain search and filtering | api/site.py, catalog/read.py, templates/home.html, cards.html | Preserve list_services/session/query, OverviewRow, q, and template context |
| Separate incident history, filtering, pagination | api/history_pages.py, catalog/incident_history.py, templates/incident_history.html, service.html, api/site.py | Preserve Incident and service_page; include router in main |
| Admin CSV and injection protection | api/export.py, catalog/export.py, templates/admin_list.html, api/admin_pages.py | /admin/export.csv, existing admin guard, PostgreSQL reads |
| Public JSON status feed | api/public_status.py, catalog/public_feed.py, api/schemas.py | /api/public/services and /{slug}; router/OpenAPI in main; existing service_overview columns |

Existing route names, model fields/enums, DTOs, function signatures and template variables must remain stable. Internal monitoring contracts do not replace external API schemas. Source requests run only in the monitor, never in visitor HTTP requests. No external-team feature is implemented by the current changes.

## Core integration log

### 21 November 2026: customer-requested AppScout rename

- Rename the Python source package to src/appscout and the distribution to appscout in pyproject.toml and uv.lock. Update all application/test imports, monkeypatch targets, Docker/Compose entry points, CLI commands and documented source paths. Shared main.py, api/{site,admin_pages,schemas}.py, catalog/read.py and reserved external modules receive only mechanical import changes required to load the renamed package; their functions and behavior are preserved.
- templates/base.html changes the common header and HTML title to AppScout. main.py sets the FastAPI title to AppScout for OpenAPI, Swagger UI and ReDoc. monitoring/sources.py sends AppScout/1.0 as its HTTP User-Agent. Documentation uses the new project name.
- Existing URL paths contain no project name and remain compatible. No route, function signature, DTO, enum, model field or template context changes. This rename does not lift the external development freeze or implement external-team features.
- Preserve existing PostgreSQL database/user names, connection strings and isolated-test ownership markers. They identify persisted infrastructure, rather than the public brand. Preserve the current checkout directory, Compose project/container identities and all volumes. No application restart, deployment, data migration or archive is performed.
- tests/test_branding.py covers the header/title across guest, catalog, service, history and admin pages, plus the OpenAPI title. Run the full regression suite and Ruff through the standalone ddtest-appscout project to verify package loading and existing routes after the rename.

Verification: 312 tests passed in 82.91 seconds in ddtest-appscout; Ruff, application/test Compose validation and appscout.devtools --help passed. The frozen lock installed and built appscout successfully. A final source scan found no old project-name references outside retained database identities and test ownership markers. Application containers and volumes were preserved.

### 19 November 2026: duplicate Cloudflare and unsupported legacy check URLs

- monitoring/catalog_policy.py: retire the exact domain cloudflare.com used by demo-cloudflare; do not match its subdomains, so the retained www.cloudflare.com service remains active. Existing retirement consumers in catalog/read.py, api/monitoring.py, runner and CLI automatically enforce this policy. No shared file, route, DTO, template or schema changes are required.
- monitoring/sources.py: register the verified Notion status.json endpoint and exact page ID 01KK2QB40MG2D5J5K7B7PVS0A6. Support existing slashless GitHub/Discord/Cloudflare homepage check URLs and Notion homepage aliases. The network allowlist still permits only exact official JSON endpoints. Missing trailing slashes had caused global_source_unavailable for legacy Discord/GitHub checks, rather than indicating a provider outage.
- Explicit working-catalog action: disable the demo-cloudflare check and point the existing demo-github, demo-discord and demo-notion primary checks to their official JSON URLs with kind=status_page. Preserve all service/check IDs, slugs, records and history; verify unchanged counts of 80 attempts and two incidents for the four affected services under service row locks. No migration, generated catalog, history deletion or application-container restart. Duplicate hiding and Notion support activate after the documented controlled API/monitor image update.
- tests/test_reddit_and_simulation.py: extend retirement regression coverage to the duplicate while asserting the retained Cloudflare detail remains available. Verify legacy URL probes persist official evidence visible in polling and Notion rejects a different provider page. README files and mvp-plan.md document the supported source and activation.

Direct real HTTPS through the isolated test container returned HTTP 200 and verified overall indicator none for GitHub, Discord and Notion. Notion therefore remains active under the customer's conditional removal instruction.

Verification: 66 targeted monitoring/source/polling/simulation tests passed in 81.67 seconds; Ruff passed and the Cyrillic scan matched zero files. The existing working monitor subsequently recorded successful official GitHub/Discord observations after the configuration repair. The older running image still reports Notion as unsupported and needs the documented update; containers and volumes were preserved.

### 19 November 2026: Reddit, retired services, and restored local simulation

This entry supersedes the earlier removal of simulation: that was an incorrect interpretation, not the customer's intended scope. Keep the local CLI and TTL overlays, with no simulation badge and no writes to real observation/incident history. The external freeze remains active.

- monitoring/sources.py: add REDDIT with exact status.json and incidents.json URLs, page ID 2kbc0d48tv3j, and verified public-DNS/TLS pinning for both endpoints. Overall status alone controls availability; parse only bounded active incident context, excluding resolved/postmortem history. An optional context failure cannot turn a valid operational status into Unknown or Down. No separate history route, vendor incident import, CSV feature or public API is implemented.
- monitoring/runner.py: collect Reddit context within the same total probe deadline, store at most three bounded items in attempt detail, and skip explicitly retired service domains both before network work and before applying in-flight results. New metadata keys official_incidents/incidents_error are internal; existing JSON fields and database enums stay compatible.
- New monitoring/catalog_policy.py defines the retired domain roots and correctly matches their subdomains. Necessary shared change in catalog/read.py: filter already queried records by domain and return no detail DTO for a retired domain. Query signatures, search SQL/q escaping, DTOs, template variables and external team's owned features remain unchanged. This is retirement enforcement, not a search implementation. Existing incident/attempt rows are preserved.
- api/monitoring.py restores Settings/Redis dependencies and reads local TTL overlays only when both explicit flags allow simulation. Preserve status/real_status/simulation/token fields, source metadata and no-store semantics. Exclude retired domains. Redis failure in local simulation mode returns 503, preserving the browser's last good display rather than creating a false recovery. Public mode ignores all overlays.
- Restore devtools.py and monitoring/simulation.py for simulate/reset only; no catalog generation/clear commands. config.py and .env.example restore deployment_mode/public and demo_simulation_enabled/false defaults. docker-compose.demo.yml explicitly enables local simulation while retaining migration-free Uvicorn startup. tests/compose.ui.yml enables the same flags only in isolated browser QA.
- static/monitoring.js restores signatures based on status/simulation/token, announces an initially active override and deduplicates repeated polls. The client never creates a simulation badge. Detail text explains the override and preserves the official status link. Counters/groups update as before.
- Replace retired-provider placeholders in templates/home.html and service_fields.html and the catalog/fields.py validation example with Reddit. Only example strings change; all field names, validation rules and form behavior remain stable.

Regression coverage includes native Reddit status/context identity, resolved history exclusion, invalid/unavailable optional context, bounded metadata, retirement domain boundaries, hidden list/search/detail/snapshot and skipped runner/apply behavior with preserved history. Simulation covers same-service isolation, real monitor continuation, reset, actual Redis TTL, invalid inputs, dual-mode gate, public refusal and Redis recovery. All repository text remains English.

Verification: 238 tests passed in the final full isolated run (84.26 seconds), 59 targeted tests passed (40.46 seconds), Ruff/Compose validation passed and the Cyrillic scan matched zero files. Real four-provider smoke persisted 4 then 8 test attempts across two processes, including native Reddit Up. Desktop/mobile browser QA confirmed CLI Down/reset/TTL, no badge, one notification and unchanged other cards. Only favicon.ico returned 404; no JS errors.

Explicit working-catalog action: add one real Reddit service/primary status_page check, disable four retired-provider checks, preserve all four retired service records and verify unchanged counts of 465 attempts and 15 incidents. No schema migration, seed/reset tooling, history deletion or application-container restart. These administrative configuration writes were requested by the customer and are separate from isolated tests. New source behavior activates on the documented controlled rebuild/restart.

### Earlier revision: global status and English-only requirement

The latest customer instruction replaces local HTTP-derived availability with verified official service-wide summaries and removes generated catalog tooling and artificial overrides. This does not lift the external team's freeze.

New core modules: monitoring/sources.py (verified official JSON adapters and network policy), monitoring/read.py (read-time global evidence/freshness validation). monitoring/runner.py retains probe/apply/run/fingerprint but now records official-source observations, immediately maps provider status, and never treats source transport errors as outages. Unknown official observations invalidate current status; legacy generic HTTP state-machine rules remain usable as pure internal domain logic, but the runtime global runner rejects HTTP observations.

No database schema/view/enum/DTO change or automatic data migration. Existing check URLs remain stored unchanged; exact GitHub/Discord/Cloudflare legacy homepage URLs map to official endpoints internally. JSON attempt detail adds policy/source_url/provider_indicator and changes the configuration fingerprint through a version constant. These are internal evidence fields. New incidents use source=status_page and generated external IDs prefixed global:; these IDs identify local episodes derived from official overall status and are not vendor incident IDs. Old detector incidents/attempts remain untouched.

Necessary shared diffs and reasons:

- catalog/read.py: import global_statuses; materialize existing filtered rows and overlay only their evidence-validated status; validate detail status the same way. Clear status_since when the projected status differs from the stored card, so an old Up/Down timestamp is not attached to new uncertainty. Search SQL, q escaping, ordering rules, function signatures, DTO fields and context are preserved. This prevents legacy or stale local-probe Down from being presented as global Down. External feed readers should use the same evidence policy rather than assuming a stale raw card is confirmed global evidence.
- templates/home.html: unknown counter caption becomes unknown; heading becomes Unknown, matching the actual meaning of unsupported/stale evidence. Group/context names remain unchanged.
- catalog/read.py incident summary: add incidents.source = 'status_page' to the existing lateral open-incident lookup. Local detector incidents must never be the current global problem summary. Search conditions, DTOs and separate history reads remain unchanged.
- templates/cards.html: show the open official incident summary only when the evidence-validated global status is Down/Degraded. Breach badges and existing variables remain unchanged.
- templates/service.html: suppress the exact old generated local-probe description; the Right now block requires an open status_page incident and a currently confirmed Down/Degraded global card. All local/official incidents remain in full history, unmodified, and no history route/pagination is implemented.
- api/render.py: source label detector becomes legacy local probe; status_page becomes official status. Enum values remain unchanged.
- api/monitoring.py: retain /monitoring/snapshot and all previous response fields; simulation=false and simulation_token=null are permanent compatibility fields. Add source_url and reason. Remove overlay/Redis dependency and return evidence-validated real status.
- config.py and .env.example: remove obsolete simulation mode flags. docker-compose.demo.yml retains its filename and Uvicorn command for compatibility, but no longer enables simulation. Main application Compose, main.py, API schemas and external team's reserved new modules are unchanged in this revision.
- static/monitoring.js and CSS: remove simulation badge/override rendering, translate all UI text into English, use en-GB dates, and link official source on details. Polling, visible-result filtering and deduplicated notifications remain. Regroup only actually moved cards/groups to avoid rebuilding identical DOM and causing scroll jumps on every poll.
- Remove runtime devtools.py, monitoring/simulation.py and scripts/{seed_demo,demo_catalog,clear_demo}. Remove the old manual synthetic UI fixture. Test configuration/data builders live only under tests/ and cannot execute against application DSNs because of the test guards.

Regression coverage: auth/catalog/search baseline; legacy Down and history preservation; identical status on HTML and snapshot; stale/changed/missing evidence; bad JSON, wrong page, source timeout/5xx; partial vs major outage; real official incident open/update/recovery and source-failure uncertainty. Repository text is checked for Cyrillic characters after translation.

Final verification: 220 tests passed in 43.56 seconds, Ruff and Compose validation passed, Cyrillic scan matched zero files. Real official-source smoke persisted 6 then 12 test attempts across separate processes, with GitHub/Discord Up, Cloudflare Degraded and unsupported consumers Unknown. Desktop/mobile Playwright covered real rendered states, no badge, filtering/reconnect and stable scroll. Application containers/data were preserved and no deployment/migration was performed. Source update commands are in mvp-plan.md.

### Previous compatible extensions

- Stage A added the opt-in monitor service (profile monitoring) without changing existing services. Persisted check_attempts.detail carried configuration/confirmed_state. 197 tests passed; six-target local HTTPS and two-process restart were tested in the isolated database. These HTTP observations have since been superseded for global status.
- Stage B added main.py import `from appscout.api.monitoring import router as monitoring_router` and `app.include_router(monitoring_router)` after admin router. templates/base.html added the monitoring stylesheet and deferred script after app.css. This was the minimal common connection point without modifying reserved page templates. The endpoint is hidden from OpenAPI and does not reserve /api/public/*.
- Stage 02 introduced only pure monitoring/results.py, state_machine.py and aggregation.py plus tests. No shared contract or schema changed.

## Frontend DOM contract

Polling recognizes a.card[href=/services/slug], article.detail on /services/slug, .pill, .card-top, .when, .summary .{status} b, and .facts > div with Last check/Status since dt labels. Existing li elements move between ul.grid sections preceded by Problems right now, Up, or Unknown. No services are added to a filtered result. The details source link is inserted separately. If the external team changes this markup, adapt the client during integration and preserve regression coverage. SSE/outbox delivery remains deferred.

## Receiving changes

1. Obtain the team's source and base-version identifier. This directory has no .git; do not assume common ancestry. The customer/team owns Git setup.
2. Compare against the agreed base and this log. Verify router order (static export/history before dynamic slug routes), DTOs/enums/view columns, admin guard and template context.
3. Integrate one feature at a time in a designated checkout after authorization, without the application DB. Keep both sides' tests; resolve incompatibilities explicitly rather than dropping assertions.
4. Run baseline and new tests through a ddtest-* project, including empty/previous schema migration checks, auth/admin, search, history, CSV injection/encoding, public feed/OpenAPI and monitoring. Complete the security stage before public deployment.

## ZIP handoff: separate request only

Include src, schema/configuration, Dockerfiles/Compose, pyproject.toml/uv.lock, tests, .env.example, README, MAIN.md, AGENTS.md and this log. Exclude .env/local secret overrides, keys/certificates, dumps/user data, volumes, .git, .venv, caches, temporary files and previous archives. Inspect contents, calculate SHA-256, extract into a clean directory and verify documented startup/tests without application data. Never add real secrets for convenience.

Supply the team's base identifier and the new source identifier (commit if available; otherwise date plus archive/source-manifest SHA-256), changed contracts and validation results. A ZIP has no Git history and does not guarantee automatic merging. The old source archive belongs to stage 01 and is not a new handoff.

## Catalog search update (20 November 2026)

The home route preserves the full trimmed search term, including domains longer than 100 characters. The card grid fits narrow viewports and wraps long text. Guest search regressions cover literal matching, long domains, query retention and filtered counts.

## Incident history (20 November 2026)

The HTML router exposes /services/{slug}/incidents with all, active and resolved
filters and 20 incidents per page. The service detail reads the five most recent
incidents and separately shows up to five ongoing official incidents when the
current status is confirmed unhealthy. History and previews share a bounded,
read-only SQL query. The history route uses the catalog's visibility policy.

## Administrative CSV export

The admin catalog links to GET /admin/export.csv. The route uses the existing
administrator guard and the same active catalog and evidence-validated statuses
as /admin. It downloads a six-column semicolon-delimited UTF-8 CSV with a BOM and disables caching.

## Public service status API

GET /api/public/services accepts q, limit (1-100, default 20) and offset (default 0).
Visible services are sorted by slug before pagination. GET /api/public/services/{slug}
returns the same six public fields or 404. Both routes expose their response models
in OpenAPI and read official evidence from PostgreSQL, independently of demo overlays.

## PostgreSQL-only runtime

Schema version 4 stores opaque login session digests and local simulation overrides in PostgreSQL. Apply the schema before updating existing API containers. The public API, monitoring history and export formats are unchanged.
