# Isolated tests

Run from the project root. Only Docker Compose is required; dependencies are installed in the test image. Never combine docker-compose.test.yml with the application Compose file.

```powershell
docker compose -f docker-compose.test.yml -p ddtest-local run --build --rm tests
```

Each independent checkout uses a separate name beginning ddtest-, such as ddtest-search, ddtest-incidents, ddtest-csv or ddtest-api. Containers, networks and volumes are isolated. Do not run simultaneous pytest sessions in one project; a session advisory lock rejects the second process. pytest-xdist is not configured.

## Commands

```powershell
# Start only isolated dependencies.
docker compose -f docker-compose.test.yml -p ddtest-local up -d --wait pg-test
# Targeted tests.
docker compose -f docker-compose.test.yml -p ddtest-local run --rm tests pytest -q -ra -p no:cacheprovider tests/test_monitoring_mvp.py tests/test_monitoring_polling.py
docker compose -f docker-compose.test.yml -p ddtest-local run --rm tests pytest -vv --tb=short -p no:cacheprovider tests/test_catalog.py -k search
# Diagnostics and lint.
docker compose -f docker-compose.test.yml -p ddtest-local logs --tail 60 pg-test
docker compose -f docker-compose.test.yml -p ddtest-local run --rm tests ruff check --no-cache src tests
# Verify resource ownership before stopping only this project.
docker compose -f docker-compose.test.yml -p ddtest-local ps
docker inspect ddtest-local-pg-test-1 --format '{{index .Config.Labels "com.docker.compose.project"}}'
docker compose -f docker-compose.test.yml -p ddtest-local stop --timeout 60
```

Volumes are retained between runs and must not be deleted. Rebuild after changing pyproject.toml, uv.lock or tests/Dockerfile. Source, tests and migrations are mounted read-only; bytecode and pytest cache are disabled.

## Isolation guarantees

- Internal test-only network, no database host ports or application network attachment. Test DSNs are explicit and do not inherit application settings.
- PostgreSQL pg-test, user downdetector_test, dedicated fixed test credentials and only two allowed databases: downdetector_test and downdetector_migrations_test.
- pytest_configure refuses collection/application imports unless TEST_ISOLATED=1, the project begins ddtest-, and both DSNs exactly match the guarded targets. Bare host pytest is unsupported and must fail closed.
- Before migrations or cleanup, helpers validate current_database, current_user and the isolated-test database COMMENT marker. Never put that marker on the application DB.
- Session advisory lock prevents concurrent cleanup of the same project. Fixtures truncate only the verified test database before/after each test. Application/custom DSNs are forbidden.
- The production psql script and SQL steps initialize the test schema. Migration tests recreate public only in the separately guarded migration database. Application tests never call Base.metadata.create_all.
- FastAPI receives explicit Settings with _env_file=None. Its real lifespan creates the administrator only in test DB. HTTPX ASGITransport does not bind a host port or make external calls.

Fail-closed check, performed before collection or migrations:

```powershell
docker compose -f docker-compose.test.yml -p ddtest-local run --rm -e DATABASE_URL=postgresql+asyncpg://downdetector:downdetector@postgres:5432/downdetector tests pytest --collect-only -p no:cacheprovider tests
```

Expected: nonzero exit with Unsafe test environment. Guards supplement rather than replace network isolation.

## Test scenarios

Use client, admin, db, service_form and check_form fixtures. pytest-asyncio runs in auto mode. Every test creates its own data and must not depend on execution order. Test-only monitoring_data.add_targets creates catalog configuration in the guarded test DB; application modules never import it. Provider JSON and timeouts in ordinary tests are controlled examples, not live outages.

Migration tests use migration_db and migrate helpers, which verify the separate target. Do not add arbitrary migration URLs or bypass safety helpers. For a reproduced defect, assert the correct behavior. Use strict xfail with a concrete reason only for an actual unresolved known defect; never change an assertion to accept broken behavior.

Search regressions cover name/domain, case, whitespace, no matches and literal percent/underscore. Monitoring tests verify official page identity, partial vs service-wide outage, no global Down from local failures, invalid JSON/5xx/TLS/timeouts, duplicates/restart/configuration, stale/legacy evidence, HTML/polling agreement and preservation of old history.

## Optional real-source acceptance

Run separately from pytest, which clears test rows:

```powershell
docker compose -f docker-compose.test.yml -f tests/compose.live.yml -p ddtest-local run --rm tests python -m tests.live_monitor_smoke
```

Only the runner joins an additional egress network. The database remains internal. The script verifies the test environment/marker, creates test catalog configuration, starts two independent monitor processes and checks persisted attempts and HTML. It never configures the application catalog.

For manual rendered UI checks, tests/compose.ui.yml exposes only the test API at 127.0.0.1:8765, explicitly enables local CLI simulation, and adds an egress network only to that container. Prepare actual test catalog/official results with live_monitor_smoke first, then run:

```powershell
docker compose -f docker-compose.test.yml -f tests/compose.ui.yml -p ddtest-local run --rm --service-ports --name ddtest-ui -d tests
# Browser: http://127.0.0.1:8765/ and /services/reddit
docker exec ddtest-ui python -m appscout.devtools simulate reddit down --ttl 120
docker exec ddtest-ui python -m appscout.devtools reset reddit
docker stop --timeout 60 ddtest-ui
```

Do not run pytest while the manual UI container is in use. Screenshots and browser traces belong outside the repository. No generated status fixture is shipped. CLI overlays are temporary PostgreSQL rows and do not modify real test monitoring history. New source/simulation/retirement regressions are in test_reddit_and_simulation.py.

## Historical verification

18 November 2026: three full runs of 76 tests passed in 32.45, 36.85 and 31.52 seconds, including nine search and three migration scenarios. Source syntax/Ruff passed and application DSN substitutions were refused before collection. Fixtures initially required fixes for event-loop scope and expired ORM state after rollback; those were test-code issues.

The first test PostgreSQL shutdown exited 137 with OOMKilled=false. After a 60-second grace timeout, restart, full tests and shutdown completed with PostgreSQL/Redis exit 0. Volumes were preserved. Expected constraint errors came from negative tests. Application container IDs, users/services/checks row counts/checksums and Alembic revision matched the baseline; / and /health returned 200. Four simultaneous developer projects were not exercised. No Git diff was possible because the supplied directory had no .git; initial comparison used 68 source hashes.

