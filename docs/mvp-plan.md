# AppScout: current delivery plan

Updated 19 November 2026. The customer's global-status requirement supersedes the local HTTP monitoring policy from stages A/B. The external-team freeze remains in force.

## Current behavior

The independent `monitor` process reads existing enabled availability checks from PostgreSQL. It requests verified official status summaries for GitHub, Discord, Cloudflare, Reddit, and Notion. No catalog records or real measurement values are generated automatically; explicit local simulation changes only the display overlay. Administrators manage catalog configuration through the existing UI.

| Provider summary indicator | Global card |
| --- | --- |
| none | Up |
| minor | Degraded |
| major (partial system outage) | Degraded |
| critical (major system outage) | Down |
| Missing/unsupported source, stale evidence, timeout, TLS/DNS failure, HTTP error, invalid JSON or page identity | Unknown |

Down means the provider reports a service-wide major outage. A single source is an attributed provider report, not an independent worldwide measurement or proof that every user is affected. Partial or regional disruptions must not be promoted to global Down. Provider reporting can lag actual events.

Official sources verified by direct HTTPS on 19 November 2026:

- GitHub: https://www.githubstatus.com/api/v2/summary.json (page kctbh9vrtdwd).
- Discord: https://discordstatus.com/api/v2/summary.json (page srhpyqt94yxb).
- Cloudflare: https://www.cloudflarestatus.com/api/v2/summary.json (page yh6f0r4529hb).
- Reddit: https://www.redditstatus.com/api/v2/status.json and https://www.redditstatus.com/api/v2/incidents.json (page 2kbc0d48tv3j).
- Notion: https://www.notion-status.com/api/v2/status.json (page 01KK2QB40MG2D5J5K7B7PVS0A6).

The legacy Cloudflare record with the exact domain cloudflare.com is retired; the retained www.cloudflare.com record stays active. Its checks are disabled without deleting stored history. Existing Discord/GitHub checks now point directly to their official summaries; slashless legacy homepage aliases are supported too. Notion remains active because its official JSON API is accessible.

The retired consumer domains are excluded from catalog results, detail pages, internal polling and monitor execution. Existing records and history are retained rather than cascade-deleted. A successful homepage request is insufficient evidence for global Up; a failed request is insufficient evidence for global Down.

## Local simulation and Reddit: current amendment

Local CLI simulation is a required feature and is restored. Earlier entries about removing it are historical and superseded. Simulation changes a PostgreSQL display overlay only, never real global card/attempt/incident rows. The CLI supports simulate <slug> down|degraded --ttl <seconds> and reset <slug>, with TTL 1-3600 seconds. Both DEPLOYMENT_MODE=local and DEMO_SIMULATION_ENABLED=true are required; defaults are public/false. The demo Compose override explicitly sets both. There is no simulation badge, no HTTP mutation endpoint, and no runtime catalog generator.

```powershell
docker compose exec api python -m appscout.devtools simulate reddit down --ttl 120
docker compose exec api python -m appscout.devtools simulate cloudflare degraded --ttl 60
docker compose exec api python -m appscout.devtools reset reddit
```

Open /services/reddit and leave the tab active. The next successful poll applies the display state and one notification. Repeated identical snapshots do not duplicate notices. Reset/TTL returns the current real official state, which may have changed while the overlay was active. Details retain the official source link and explain the local override; the snapshot exposes real_status separately from effective status. Overlay storage errors return 503 in local simulation mode and the UI retains its last good display until recovery. Public mode ignores overlays entirely.

Reddit uses status.json for its overall indicator. incidents.json provides optional active incident context only. Resolved and postmortem records are excluded; at most three bounded active items are stored in the real attempt detail. Partial incident context never overrides the official overall indicator. Context fetching shares the total probe deadline, and failure cannot discard a valid status response. This is monitoring-source support, not the external team's separate incident-history or public JSON feature.

The three retired consumer domain roots and subdomains are excluded from the active list, filtered output, details, polling and monitor execution. Existing rows/history are preserved. In-flight results for retired services are rejected. The working catalog can keep historical records without showing those services as active. The active supported provider set is GitHub, Discord, Cloudflare, Reddit and Notion; no generated demo catalog is restored.

### Verification and working catalog update

Final isolated suite: **238 passed in 84.26 seconds**; targeted source/polling/simulation tests: **59 passed in 40.46 seconds**. Ruff and both local-demo/UI Compose configurations passed. Repository-wide Cyrillic scan matched zero files.

Real official-source smoke ran twice in separate processes on the guarded test DB: 4 then 8 attempts. Reddit, GitHub and Discord reported Up; Cloudflare reported partial disruption and displayed Degraded. Reddit's native status and incidents endpoints were fetched successfully. Closed historical incidents did not change the overall Up status.

Browser QA used MCP Playwright because the Browser plugin was unavailable: separate ddtest-ui at http://127.0.0.1:8765/, desktop 1280x850 and mobile 390x844. Verified Reddit Up -> CLI Down -> reset Up, a single notification for repeated identical polls, unchanged other services, correct grouping/counters, no simulation badge, and Degraded TTL -> real Up. Mobile detail retained the official Reddit source link and explicitly explained the local override. No horizontal overflow or scroll jump was observed. No JavaScript errors; the initial favicon request returned 404. Screenshots are outside the repository.

At the customer's explicit request, a single Reddit service and enabled primary status_page check were added to the existing application catalog using its real official URL, without generating cards or measurements. Four checks belonging to the retired domain roots/subdomains were disabled. All four historical service records, **465 attempts and 15 incidents** were retained and verified after the transaction. No rows/history were deleted, no migration ran, and application containers were not restarted. The source-level retirement filter and restored CLI require the controlled image update below to activate in the running application. The working /health remained 200.
## Existing installation: update without automatic migrations

These commands rebuild/recreate only API and monitor. They require the installed schema described in README.md. They do not recreate PostgreSQL, generate catalog rows, reset history, or apply SQL schema updates. Execute a controlled restart when ready; implementation/testing does not itself restart application containers.

```powershell
# Run from your existing project directory.
docker compose -f docker-compose.yml -f docker-compose.demo.yml --profile monitoring build api monitor
docker compose -f docker-compose.yml -f docker-compose.demo.yml --profile monitoring up -d --no-deps api monitor
docker compose --profile monitoring logs --tail 40 monitor
```

`docker-compose.demo.yml` selects plain Uvicorn startup without migrations and explicitly enables local CLI simulation. The normal settings default to public mode with simulation disabled. See the simulation commands in README.md.

Open http://127.0.0.1:8000/ and `/services/github`. Keep the tab open: internal polling refreshes cards, detail status, group membership, and counters every two seconds after the previous request completes. Repeated identical states do not duplicate notifications. A request timeout is four seconds. Connection failures preserve the last DOM snapshot and display an English reconnect message. Background tabs and failed requests can delay updates. Up to 200 visible slugs are refreshed. Incident lists still require a page reload.

## Configure actual sources

Add services through the existing administrator catalog form, then add one enabled primary `status_page` check using the appropriate official JSON URL above. Do not create multiple primary checks. A 60-second interval and at least a five-second timeout are reasonable local defaults; source acquisition latency is never interpreted as degraded service status.

For compatibility, existing primary checks with exact URLs `https://github.com/`, `https://discord.com/`, , `https://www.cloudflare.com/`, `https://www.reddit.com/` or `https://reddit.com/` are internally mapped to the matching official summary. Stored check URLs/signatures are not rewritten. Other arbitrary HTTP addresses are not requested. Unsupported sources produce a diagnostic Unknown result without network access.

The runner performs one initial refresh on startup, then follows each check's persisted schedule. A PostgreSQL advisory lock prevents concurrent runners. Duplicate/older slots and results from changed configurations are rejected. A policy version in the configuration fingerprint prevents old local-probe evidence from being reused. Attempts, check state, card, and official incident updates commit atomically. Extra checks cannot override the primary global status. A valid official indicator takes effect immediately. Source failure changes current status to Unknown but never falsely closes an existing official incident; only a verified operational summary closes it.

HTML and internal polling both validate the latest enabled primary check evidence, configuration fingerprint, official source URL, policy version, and freshness (two intervals). Old local or generated card values are displayed as Unknown even before the new monitor runs. Old local-probe incidents remain in history, labeled `legacy local probe`; they are excluded from current-global-problem presentation without deleting or falsely resolving history. Current incident summaries require official-source incidents and a confirmed Down/Degraded global card, so missing/stale evidence cannot present an old incident as a current global outage.

## Network boundaries

Exact HTTPS allowlist, port 443, validated public DNS addresses pinned to the connection, verified TLS/SNI, no proxies, redirects or cookies. JSON bodies are bounded to 1 MB. A total async deadline and bounded two-thread executor constrain slow sources; response body reads also observe the deadline. A source's page ID and overall indicator must match the adapter contract. No insecure TLS fallback is provided. DNS cancellation still depends on the OS; timed-out background work cannot write results.

## Verification commands

```powershell
docker compose -f docker-compose.test.yml -p ddtest-local run --build --rm tests
# Optional real official-source smoke: run separately from pytest.
docker compose -f docker-compose.test.yml -f tests/compose.live.yml -p ddtest-local run --rm tests python -m tests.live_monitor_smoke
# Stop only the verified test project; keep its volumes.
docker compose -f docker-compose.test.yml -p ddtest-local stop --timeout 60
```

Ordinary tests use controlled provider JSON and failures. They never disable actual services or clear application data. Test-only catalog fixtures are confined to `tests/`; runtime modules do not import them. The live smoke creates catalog configuration only in the guarded test database and runs real source requests in two independent processes.

## Historical delivery evidence

- Stage 01: 76 tests passed in three complete isolated runs (32.45, 36.85, 31.52 seconds). Production DSN substitution was rejected before collection. Existing container/data/schema checks matched their baseline.
- Stage 02: 103 pure state/aggregation tests passed after four additional stale-incident cases; the preceding combined run had 175 passing tests. No application contracts or migrations changed.
- Stage A: 197 tests passed in 45.30 seconds. Real local HTTP requests reached six targets in test DB; GitHub/Discord/Spotify/Cloudflare succeeded, while YouTube/WhatsApp had network failures. These were local observations and are no longer used as global status evidence. Restart/duplicate/configuration/allowlist behavior was tested.
- Stage B: 209 tests passed in 86.74 seconds, then 13 targeted tests including a newly added shared-template regression passed in 36.54 seconds. A later three-service regression brought that file to 14 passing tests in 21.22 seconds. Browser checks covered desktop 1280x850 and mobile 390x844, grouping, reconnect and filtering. The old artificial status workflow was subsequently removed by the current requirement.

No new dependencies or migrations are required for the global-status revision. Final deployment/ZIP handoff remains a separate task; do not generate archives automatically.

## Global-status revision verification: 19 November 2026

Final complete isolated suite: **220 passed in 43.56 seconds**, Ruff passed. The preceding full run passed the same 220 tests in 45.11 seconds; targeted monitoring checks also passed. The final run includes the shared current-incident filter and legacy-history regressions.

Real official-source smoke ran in two independent processes: 6 then 12 attempts in the guarded test DB. GitHub and Discord reported Up; Cloudflare reported partial disruption and displayed Degraded; consumer Spotify/WhatsApp/YouTube displayed Unknown with global_source_unavailable and were not requested locally. The real Cloudflare HTML detail route returned 200. These are point-in-time provider reports, not permanent health claims.

Rendered checks used MCP Playwright on a separate ddtest-ui at http://127.0.0.1:8765/ (desktop 1280x850, mobile 390x844). Browser plugin was unavailable. Page identity/content and absence of framework error overlays passed; no JavaScript errors were observed (initial favicon.ico request returned 404). English-only card/detail text, zero simulation badges, one-service filtered output, disconnect/reconnect warning, duplicate suppression, and no horizontal overflow were checked. An unchanged-poll scroll jump was found and fixed by avoiding redundant DOM moves; scrollY remained zero through multiple polls. Screenshots were moved outside the source tree.

Repository-wide Cyrillic scan found **0 matching files**. Removed runtime data-generation/clear/simulation commands have no executable references. English documentation replaces the previous language versions and marks historical requirements explicitly. Current source changes were not deployed to the application's running containers: IDs and running state were preserved, /health remained 200, no application migrations or manual data/status resets occurred. Test containers are stopped with exit 0 and their volumes retained. Use the controlled update commands above to activate the revised application images.


