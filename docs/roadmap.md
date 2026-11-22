# AppScout roadmap

Updated 19 November 2026. The accelerated A/B delivery plan replaced original stages 03-08 for the MVP. The customer's subsequent global-status requirement supersedes local HTTP-derived public availability. Follow mvp-plan.md for current behavior and commands. This English consolidation retains the original roadmap's intent, dependencies and unimplemented work; it must not be executed automatically. The external-team freeze remains active.

## Working order

Preserve the application, interface, PostgreSQL, authentication, migrations and user data. Perform one requested stage at a time, leaving a working API, relevant tests and a concise evidence-based report. Validate migrations in isolated test databases before any separately authorized application upgrade. Never use data-reset tooling to verify the application. Do not infer approval to implement external-team features.

P0 blocks correct/safe monitoring; P1 covers reliability, original MAIN completeness and readiness for publication; P2 covers additional sources and scale. Complexity/cost estimates are relative engineering scope, not token/money/time budgets.

The original order was 01 -> 02 -> 03 -> 04 -> 05 -> 06 -> 07 for HTTP monitoring, then 08 -> 09 for live delivery/operations, followed by 10-12 for additional sources. Stage 08 could follow 05 and stage 09 could start after 01, with final checks after dependencies. That distributed plan is historical; the MVP uses one process and polling.

## Current MVP invariants

1. Public status is derived only from fresh, matching, verified official service-wide evidence. No local HTTP success/failure establishes global Up/Down. Unsupported consumer services are Unknown; partial disruption is Degraded; the official critical overall indicator is Down.
2. API requests never perform external I/O. PostgreSQL persists checks, schedules, observations, cards and incidents. PostgreSQL also holds sessions and explicitly enabled local demonstration overlays. Generated catalog data tooling is removed; simulation never writes real monitoring history.
3. Network access uses an exact HTTPS allowlist, public-IP validation and connection pinning, verified TLS, bounded bodies/concurrency/deadlines and no redirects/proxies. Source acquisition errors are Unknown.
4. Result application locks service then check, verifies configuration fingerprint/policy, rejects duplicate/old slots, and commits attempt/state/card/official-incident changes atomically. No late network result writes itself.
5. A failed official source makes current status Unknown without falsely closing an open official incident. Verified operational evidence resolves the incident. Old local-probe history is preserved and labeled legacy; current global presentation excludes it.
6. Read-time validation applies to both HTML and internal polling, including evidence freshness of two intervals and invalidation after configuration changes. Extra availability checks cannot downgrade the primary global status.
7. No new migration/dependency is required for the current global-only implementation. Existing schema/view/DTO/routes remain compatible. New internal attempt JSON keys are documented in external-integration.md.

## Historical distributed architecture

Visitor -> FastAPI/Jinja2 -> PostgreSQL catalog/cards/history.
Scheduler -> PostgreSQL check_runs -> Redis broker -> Taskiq worker -> safe adapters -> atomic result application.
Outbox publisher -> Redis pub/sub -> SSE invalidation -> PostgreSQL snapshot.

The original target had api, scheduler, worker, postgres and redis. Publisher would be a managed worker loop using row locks. Runtime httpx/Taskiq/Redis transport versions would be selected and locked only during implementation, after verifying ack/redelivery semantics. PostgreSQL would own scheduling; Redis or process memory would not be authoritative.

## Historical state/aggregation rules

Pure domain functions introduced in stage 02 support generic observations independently of the runtime global adapter. Generic HTTP success increments success streak, first success can leave Unknown, recovery from Degraded/Down requires the configured threshold (default two). Slow responses immediately degrade Up/Unknown but do not recover a confirmed Down. Failure streak reaches Down only at the configured threshold (default three). Generic ambiguous observations reset streaks while retaining state. A gap over two intervals resets streaks; missed slots are not fabricated failures. Equal/older slots are ignored.

Those local HTTP rules are no longer permitted to update public global cards: runner.apply accepts only matching official-status observations. Official indicators are immediate. The current adapter normalizes Statuspage major/partial outage to minor/Degraded and critical to Down. An unavailable official observation now makes current status Unknown. Existing pure legacy aggregation tests remain as domain regression coverage, not a claim that local probes establish global health.

The original primary/extra aggregation allowed fresh unhealthy extras to lower an Up primary to Degraded; breach/disabled/stale extras did not participate, absent primary was Unknown, duplicate primaries were configuration errors. The global runtime now uses only primary official status.

## Future transaction and scheduler design

For a distributed implementation, claim work in a short transaction, perform network I/O outside row-locking transactions, and apply the result in a second short transaction. Lock service/check/state in one order for all writers, including edit/archive. Use conflict-safe lazy state/card creation and unique attempt check/slot with insert-on-conflict to prevent duplicate streak/incident/outbox changes.

Validate run/lease, config_revision, enabled/archive, slot order and idempotency. A late response may be kept historically but must not change current state. An expired lease or changed configuration must not produce current evidence. Card changes, incident lifecycle, check schedule and outbox invalidation must commit together. Redis publication cannot be atomic with SQL commit; use durable outbox retries and idempotent client refresh.

PostgreSQL should own due runs and recovery after broker loss. Scheduler claim/enqueue state requires safe retries, bounded catch-up, lease expiry and skip-locked locking. Configuration revision is needed to detect edit-then-restore ABA changes; the current JSON fingerprint cannot detect an ABA edit between reads. Retries must reuse the same logical slot rather than fabricate failure counts. Queue transport semantics need explicit research before adoption.

## Original stages and acceptance criteria

### 01. Isolated test foundation — completed

P0, medium scope, no prerequisites. Add standalone docker-compose.test.yml, test Dockerfile, guarded fixtures and documentation. Isolate database/Redis credentials, network, volumes and project naming. Validate exact DSNs before application imports; verify live database identity/marker before migrations/cleanup. Run real Alembic migrations on empty and previous schema, auth/catalog/search baseline and unsafe-DSN refusal. Preserve application data/container hashes and record evidence.

Result: 76 tests passed in three isolated runs, including nine search and three migration tests. Full details are in tests/README.md. No production migration or data cleanup occurred.

### 02. Result contracts and pure state machine — completed

P0, small-to-medium scope, depends on 01. New monitoring/results.py, state_machine.py and aggregation.py plus unit tests. Define typed immutable observations, thresholds, state, slot idempotency, incident actions, primary/extra/breach separation and freshness. No network/database dependencies in the functions. Cover all state/result pairs, streak interruption, thresholds, gaps/duplicates, official indicators, stale incident rules and invalid payloads.

Result: 103 pure tests after four additional stale cases. A preceding combined run passed 175 tests. Shared API/ORM/templates remained unchanged. Current global-source uncertainty behavior is explicitly updated and tested under the newer requirement.

### 03. Durable execution schema and history preservation — deferred original design

P0, medium scope, depends on 01-02. Add only forward Alembic migrations for check configuration revision, archive metadata, run/slot/lease records, state ordering and supporting indexes. Keep existing view columns. Validate empty/previous schema upgrades and constraints in isolated DB. Establish archive rather than cascade deletion for durable measurement/history requirements. Coordinate archive visibility with external search/export/public-feed work before changing shared readers.

The accelerated MVP uses versioned JSON detail rather than a new schema. It does not claim distributed leases or full ABA detection.

### 04. Safe outbound adapter — implemented in reduced official-source form

P0, medium scope, depends on 01-03 in the original design. Validate actual public DNS A/AAAA addresses, pin the socket, preserve original TLS hostname/SNI, disallow URL credentials/env proxies, bound response body/redirect count/time/concurrency and categorize failures. Test private/mixed DNS, rebinding-related boundaries, redirect attacks, malformed/TLS/rate-limited responses, slow bodies and deadlines with controlled peers.

Current implementation deliberately disallows redirects and arbitrary URLs, reads bounded official JSON, verifies page identity, and never maps source transport/HTTP errors to global outage. DNS cancellation remains OS-dependent; bounded late work cannot mutate DB.

### 05. Atomic observation application — implemented for one process

P0, medium-to-high scope, depends on 02-04. Preserve lock order, configuration validation, unique slots, current-state ordering and single-transaction card/incident updates. Original distributed plan additionally required run/lease and outbox validation. Test concurrent duplicates, stale/late responses, edit/archive races, primary aggregation and degraded/down/recovery lifecycle. Do not lose history on retries or restart.

The current implementation serializes per service and uses an advisory lock for one runner. Official incidents carry source provenance and global: episode IDs; they are not a vendor incident import or external history feature.

### 06. Durable scheduler, Taskiq and worker — deferred

P0 for distributed design, high scope, depends on 03-05. Choose compatible locked packages only after checking transport ack/redelivery/visibility behavior. Claim due rows with locks, establish lease/retry/backoff, enqueue idempotently, recover after Redis loss and control shutdown. Keep admin bootstrap/migrations out of workers. Test scheduler duplication, worker crash before/after commit, broker outage/recovery, expired leases and restart with persisted work.

The MVP instead has one opt-in monitor Compose service, PostgreSQL schedule and exclusive advisory lock. Missing schedules do not create synthetic failures. This is a conscious scope reduction, not a distributed-delivery guarantee.

### 07. End-to-end monitoring acceptance — completed for reduced MVP

P0, medium scope, depends on implemented result/adapter/application pieces. Exercise real-source -> observation -> DB -> card/incident -> HTML, recovery, duplicate/restart/configuration and baseline auth/catalog/migrations. Show Unknown for absent/stale/unsupported evidence. Preserve history and avoid redesign. Full bounded/paginated attempt history remains future work and the external team's separate incident-history feature stays reserved.

Use only isolated databases/Redis and controlled failures, never take down real services. A successful source request proves source availability/report retrieval at that time, not worldwide independent health measurement.

### 08. Outbox and SSE live updates — deferred

P1 for original HTTP MVP, depends on atomic application. A future publisher would select unpublished rows with FOR UPDATE SKIP LOCKED, publish before marking and retry idempotently. SSE would acknowledge subscription before snapshot, buffer/drain invalidations, provide heartbeat/bounded buffers/disconnect cleanup, avoid persistent DB sessions and disable proxy buffering. Reconnect and periodic resync repair missing pub/sub signals.

Tests would include commit without publisher, Redis outage, crash between publish/mark, events during snapshot, reconnect after multiple transitions, lost live signal, multiple API processes and client cleanup. The current MVP uses bounded two-second polling with deduplicated notices instead; no WebSocket is needed.

### 09. Administrator security and operations — required before public exposure

P0 before publication, P1 for local MVP; medium scope, can begin after 01 with monitor checks after its dependencies. Add CSRF tokens and Origin/Referer policy to HTML and cookie-auth JSON mutations, including login/logout; preserve role guards. Rate-limit normalized account/source identities without trusting arbitrary forwarded IPs. Bound Argon2 thread offload and define Redis-failure behavior. Bring HTML session rotation in line with JSON login.

Separate bootstrap from explicit existing-password/role rotation. Use real secret management, HTTPS/Secure cookies, internal DB/Redis ports, non-root images and restart policies. Add dependency readiness separate from liveness, monitor heartbeat, overdue/run age/outbox/stale metrics and redacted correlation logging. Validate backup/restore and controlled migration runbooks in test environments.

Acceptance includes wrong/missing/valid CSRF, role/session/cookie tests, rate-limit/Redis failure, readiness 503 for failed dependencies, stale monitor detection and isolated restart/restore. Development defaults are not production readiness.

### 10. Official sources and fallback — current verified subset implemented

P1, medium scope. Support a specific versioned JSON format and validate official page identity, overall indicator, partial/global scope and schema. Do not scrape arbitrary HTML or substitute business/developer product status for consumers. Network or parsing errors are Unknown. Expand adapters only after verifying the source and adding recorded payload tests. Add/configure services through administrator workflow, never runtime catalog generation.

The original local HTTP fallback proposal is canceled for public global status. External vendor incident imports would require real vendor IDs and deduplication; current global: IDs identify local episodes derived from official summaries, not imported vendor incidents. The three retired consumer domains are excluded from active catalog/monitoring; Reddit is supported through its official overall status feed and active incident context.

### 11. HIBP breach catalog — future, separate from availability

P1/P2, medium scope, depends on isolated I/O/idempotent persistence and current official API research. Centralized hourly metadata sync or domain-deduplicated requests, identifying User-Agent, attribution, rate-limit/backoff/Retry-After handling and ModifiedDate updates. Store catalog publication separately from breach date; document transparent local severity policy. Missing records do not prove no breach. Never change availability or create outage incidents, and never render untrusted HTML as safe.

Tests need insert/update/deduplication, throttling/503, malformed data, retention and unchanged availability. Recheck API/subscription/license terms before implementation; the historical audit is not a current contractual guarantee.

### 12. RSS and scaling — future

P2, medium/high scope, depends on adapters/history/security. Define bounded feeds, safe XML parsing and timestamps, stable item IDs and deduplication. Treat vendor incident/news records separately from direct global status. Add pagination/retention, measured indexes and load/latency budgets before introducing more workers/shards. Validate backpressure and recovery without losing or fabricating events.

## Acceptance and next work

Current acceptance covers verified official Up/Degraded/Down, unknown on unavailable/unsupported/stale sources, atomic history, recovery without false resolution, independent services, restart/configuration/duplicates, compatible auth/catalog/search and polling. Real-source smoke must run separately from pytest and only on ddtest resources. Never fabricate an outage to make the demonstration pass.

Explicit local outage simulation is a required demonstration feature. Validate simulate/reset/TTL, service isolation, and unchanged real history. No simulation badge or runtime catalog generators are permitted. Future tasks must state scope and external-team boundaries, implement one stage at a time, record actual tests/limits, and stop before any unrequested archive, public deployment or integration.

