# AppScout: historical technical audit

Audit date: 18 November 2026. This is an English consolidation of the original audit; current behavior is documented in mvp-plan.md. Findings describe the supplied baseline, not a claim that later monitoring work is absent. The original requirements are in MAIN.md, with later customer instructions taking precedence.

## Evidence and boundaries

The supplied source directory had no .git. Commit identity and history could not be established. The baseline implemented a server-rendered catalog, authentication, administrator CRUD and display of stored statuses, incidents and breaches. It did not yet implement scheduling, network adapters, state transitions, atomic results or browser updates.

The audit changed only audit/roadmap documentation. Application containers were not restarted, migrations/demo cleanup were not run, and user data was not changed. SQL inspection used read-only transactions. No subagents, dependency installation or tool downloads were used. No numerical claim about the remaining Codex token/time budget was made. Readable source demonstrates implementation intent; only explicitly described runtime checks prove execution.

## Architecture map

| Area | Baseline responsibility |
| --- | --- |
| main.py | create_app/lifespan, async engine/session factory, Redis, ensure_admin, routers and static |
| config.py | DATABASE_URL, REDIS_URL, bootstrap administrator, cookies and session TTL; optional .env |
| db/session.py and api/deps.py | Async SQLAlchemy session factory with expire_on_commit=False; dependency rollback on unfinished transactions |
| api/auth.py, schemas.py | JSON register/login/logout/me and validated request/response contracts |
| api/site.py, render.py, templates | Public catalog/details, login/register/logout forms and Jinja2 rendering |
| api/admin_pages.py | Administrator guard and service/check CRUD forms/routes |
| catalog/read.py | Parameterized list/detail/check reads and DTOs; name/domain search and status sorting |
| catalog/write.py, fields.py | CRUD commits and form validation |
| auth/accounts.py, passwords.py, sessions.py | Registration, authentication/bootstrap, Argon2id, opaque random Redis session tokens |
| db/metadata.py and Alembic | Nine models, async migration environment and three sequential revisions |
| Background work | None at baseline; Redis held sessions only |

Visitor requests read PostgreSQL and optionally Redis; they do not query third parties. Public catalog access requires no registration. A separate catalog JSON API was not required for the existing HTML interface and is reserved to the external team.

Baseline Compose had api/postgres/redis, PostgreSQL 17 with a named volume, and Redis 7 without declared volume/AOF. Database, Redis and API ports were exposed on all interfaces. API waited for database/Redis health. Docker used Python 3.13 slim, frozen non-dev uv installation and root user. API startup invoked Alembic before Uvicorn; this command was inspected, not executed during the audit. Multiple API replicas require a single controlled migrator.

The observed running versions were Python 3.13.18, FastAPI 0.143.3, SQLAlchemy 2.1.5, asyncpg 0.32.0, redis-py 8.1.0, Alembic 1.20.0, Pydantic 2.14.1 and Uvicorn 0.54.0. These were local measurements, not claims about latest releases. httpx was a dev dependency; Taskiq was absent. uv.lock pinned dependency resolution.

## Database assessment

All nine tables and service_overview existed. ForeignKeyConstraint was used without ORM relationships. Deleting a service cascaded to checks, cards, incidents, breaches and outbox; deleting a check cascaded to state/attempts and set incident attempt references to NULL. This existing destructive CRUD behavior conflicted with future durable-history requirements and was not changed by the audit.

| Object | Constraints and use at baseline |
| --- | --- |
| users | UUID PK, unique email/nullable username, admin/user roles and username regex; used by auth/bootstrap |
| services | UUID, unique slug/domain, regex, HTTPS homepage, creator SET NULL; public/admin CRUD |
| checks | http/status_page/rss/breach kinds; primary/extra/breach purposes; interval 30-86400 s, timeout 100-30000 ms, slow below timeout, thresholds 1-20; breach consistency; unique service/kind/url including NULL; unique primary and due index. CRUD only, no scheduler. A primary was at most one, not guaranteed present; even a disabled primary occupied the unique constraint |
| check_attempts | Identity bigint, unique check/slot, four result values, optional HTTP/latency/vendor, bounded time relationships and JSON object. No application writer at baseline |
| check_states | PK/FK check, nonnegative mutually exclusive streaks and latest result/slot. No transition code at baseline |
| service_cards | UUID service FK, unknown/up/degraded/down, status/check/update timestamps. Read by view; baseline demo script assigned statuses directly |
| incidents | UUID, service/attempt references, degraded/down, detector/status_page; external ID iff source=status_page; at most one open detector; unique external IDs per service and descending time index. Displayed but no automatic lifecycle |
| breaches | Unique service/source/external name, hibp source, severity and JSON classes, publication index. Displayed without importer |
| outbox_events | Identity, service FK, validated event type, JSON and unpublished-row index. No publisher/consumer |
| service_overview | Ordinary view joining service/card and breach counts with unknown/zero defaults. No freshness evaluation or independent measurement |

Revision chain: 0001_create_users -> 0002_monitoring_schema -> 0003_add_username. The last added nullable unique username and regex. Live head/view/indexes and selected check/state/incident constraints were inspected; exhaustive schema drift was not tested. Applied migrations must not be rewritten.

The schema was a useful base but needed execution/revision/lease state, idempotent application, freshness, archive/history policy and transactional notification design for the original distributed plan. JSON detail could support a deliberately smaller single-process MVP, as later implemented. A schema does not itself implement monitoring.

## Business logic and UI

Account registration hashes passwords, enforces uniqueness and user role; login validates credentials; sessions use server-side Redis TTL. Administrator routes have a role guard. JSON session rotation exists; HTML rotation and bootstrap behavior needed review. Existing bootstrap email is returned without changing role/password, so environment changes do not rotate existing credentials or elevate an existing user.

At audit time, login/logout, registration, service/check create/edit/delete and authenticated administrator/user access were not exercised via POST because they would change application data. Their source implementation was not presented as an end-to-end runtime test.

Catalog search used parameterized SQL and escaped percent, underscore and backslash. Cards were grouped/sorted by stored status; service details displayed open/closed incidents and separate breaches. Attempts were not exposed. Templates used normal escaped Jinja2 output; no unconditional safe HTML was found. base.html JavaScript only handled form validation. Five demo-* rows existed; consumer YouTube/WhatsApp were absent. These facts were historical, not a current desired catalog.

## Read-only runtime checks

| Check | Result on 18 November 2026 |
| --- | --- |
| Compose | api/postgres/redis running and healthy; no background service |
| GET endpoints | /health, /, /?q=discord, /services/demo-discord, /login, /register, /openapi.json and /static/app.css returned 200 |
| Missing detail | /services/audit-missing returned 404 |
| Anonymous admin | Guard redirects to login (303 by code); urllib followed to final 200 |
| Anonymous auth/me | 401 |
| Alembic | current/heads/database version agreed on 0003; no upgrade/downgrade |
| Redis | PONG; session keys not extracted |
| Logs | Last 65 lines per service and API ERROR/Traceback/WARN/startup search showed no application error. PostgreSQL temporary init-server shutdown and local trust warnings were expected initialization output |
| Table counts | users 1, services 5, checks 5, states 0, attempts 0, cards 4, incidents 3, breaches 2, outbox 0 |
| Status provenance | All services were marked Demo; stored statuses had no measurement attempts behind them. Demo scripts were not run |
| Tests | No tests directory/files or pytest in API container. Earlier README claims of 74 tests/fixtures were unsupported by the supplied tree |

Health checked only the API process, not current database/Redis readiness or monitor activity. Restarts, Redis failures, concurrent jobs, migration tests, browser validation and load tests were not performed in the audit. Later isolated stages supplied their own evidence.

## Security and operational findings

| Priority | Finding and consequence |
| --- | --- |
| P0 before network worker | Form validation alone cannot prevent DNS rebinding/private resolution. Validate all public A/AAAA addresses for the actual pinned connection; verify TLS hostname/SNI; enforce redirect/port/body/deadline/concurrency limits and disable environment proxies/URL credentials |
| P0 before public deployment | Fixed local credentials, COOKIE_SECURE=false and exposed database/Redis ports are development defaults. Use secret management, internal ports, HTTPS/Secure cookies and explicit password rotation |
| P0 administrator actions | Missing CSRF tokens/origin policy on HTML POST and cookie-auth mutations. SameSite=Lax reduces some attacks but is not a replacement |
| P1 authentication | No login/register rate limits; synchronous Argon2 in async handlers can block CPU/event loop. Use bounded offload and defined Redis-failure behavior |
| P1 recovery | No durable scheduler/queue/restart policies at baseline; reconstruct work from PostgreSQL, not volatile Redis. Lost sessions may require login again |
| P1 observability | No dependency readiness, monitor heartbeat, scheduling/outbox lag or stale metrics. A healthy API could show old status indefinitely |
| P1/P2 history growth | No pagination/retention for incidents, breaches or attempts. Add measured limits/indexes as needed; preserve historical rows |
| P2 timestamps | Server-local timezone affected displayed dates. Choose explicit timezone/client formatting |

## HIBP research: historical evidence

Web/MCP search failed with transport errors. Official https://haveibeenpwned.com/API/v3 documentation was read through direct HTTPS on 18 November 2026. One public metadata GET to /api/v3/breaches?Domain=adobe.com with identifying User-Agent and no API key returned 200 with one record. This was a point-in-time check, not an SLA.

The public catalog includes Name, Domain, BreachDate, AddedDate, ModifiedDate, PwnCount, DataClasses and verification metadata. Email/domain-address search needs subscription access and is outside scope. Official documentation required identifying User-Agent and HIBP attribution/link under CC BY 4.0. Limits vary by endpoint/subscription; a universal free RPM was not established. Recheck current terms before implementation.

Recommended future sync: centralized hourly metadata fetch or domain-level deduplication, ModifiedDate updates, Retry-After/backoff/503 handling, AddedDate as publication and BreachDate separately, transparent local severity policy. Missing records do not prove no breach. HIBP is published-history metadata, not real-time intrusion detection. Breaches must never change availability or create outage incidents; external HTML Description must not be inserted as safe HTML.

## Original future architecture recommendations

Keep FastAPI/Jinja2, PostgreSQL/SQLAlchemy/Alembic, Redis and Compose. The original MAIN proposed Taskiq; concrete Redis broker ack/redelivery/visibility semantics had not been researched and were not guaranteed. For future server-driven updates, SSE is sufficient; WebSocket is unnecessary without bidirectional features.

A future SSE subscriber should acknowledge Redis subscription before reading the PostgreSQL snapshot, buffer invalidations during the snapshot and refresh afterward. Reconnect and periodic resynchronization are required because pub/sub is not history. Do not hold a database session for the connection lifetime. These were recommendations, not implemented audit results.

Explicitly decide initial unknown behavior, streak resets/gaps, slow recovery, extra-check freshness, degraded-to-down incident updates, archive policy and fallback semantics before implementation. The current global-only rule supersedes local HTTP fallback for public status; see roadmap.md and mvp-plan.md.
