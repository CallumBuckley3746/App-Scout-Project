import asyncio
from subprocess import CalledProcessError
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests.safety import MIGRATION_URL, ROOT, apply_schema, verify_database


@pytest.fixture
async def migration_db():
    # Dedicated second database: migration tests never downgrade the application's test DB.
    engine = create_async_engine(MIGRATION_URL, poolclass=NullPool)

    async def reset():
        async with engine.begin() as connection:
            await verify_database(connection, MIGRATION_URL)
            await connection.execute(text("DROP SCHEMA public CASCADE"))
            await connection.execute(text("CREATE SCHEMA public"))

    try:
        await reset()
        yield engine
    finally:
        try:
            await reset()
        finally:
            await engine.dispose()


async def migrate():
    await asyncio.to_thread(apply_schema, MIGRATION_URL)


async def test_empty_database_reaches_actual_head_and_schema(migration_db):
    await migrate()
    async with migration_db.connect() as connection:
        assert await connection.scalar(text("SELECT version FROM schema_version")) == 4
        tables = set((await connection.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname='public'"
        ))).scalars())
        assert tables == {
            "schema_version", "user_sessions", "simulation_overrides", "users", "services",
            "checks", "check_states",
            "check_attempts", "service_cards", "incidents", "breaches", "outbox_events",
        }
        assert await connection.scalar(text("SELECT count(*) FROM service_overview")) == 0
        constraints = set((await connection.execute(text(
            "SELECT conname FROM pg_constraint WHERE connamespace='public'::regnamespace"
        ))).scalars())
        assert {
            "uq_users_email", "uq_users_username", "ck_users_username", "ck_users_role",
            "uq_services_slug", "uq_services_domain", "uq_checks_target",
            "ck_checks_interval_seconds", "ck_checks_breach_purpose", "ck_checks_breach_url",
            "uq_check_attempts_slot", "ck_check_states_one_streak", "uq_breaches_external",
            "fk_incidents_opened_by_attempt_id_check_attempts",
        } <= constraints
        indexes = set((await connection.execute(text(
            "SELECT indexname FROM pg_indexes WHERE schemaname='public'"
        ))).scalars())
        assert {
            "uq_checks_one_primary", "ix_checks_due", "uq_incidents_one_open_detector",
            "uq_incidents_external", "ix_outbox_events_unpublished",
        } <= indexes


@pytest.mark.parametrize("version,legacy", [(1, True), (2, True), (3, True), (3, False)])
async def test_adopt_existing_database(migration_db, version, legacy):
    revisions = ["0001_create_users", "0002_monitoring_schema", "0003_add_username"]
    async with migration_db.begin() as connection:
        driver = (await connection.get_raw_connection()).driver_connection
        for step in sorted((ROOT / "schema/steps").glob("*.sql"))[:version]:
            await driver.execute(step.read_text())
        if legacy:
            await connection.execute(text(
                "CREATE TABLE alembic_version (version_num varchar PRIMARY KEY)"
            ))
            await connection.execute(text("INSERT INTO alembic_version VALUES (:v)"),
                                     {"v": revisions[version - 1]})
        else:
            await connection.execute(text(
                "CREATE TABLE schema_version (version integer PRIMARY KEY)"
            ))
            await connection.execute(text("INSERT INTO schema_version VALUES (3)"))
    user_id, service_id = uuid4(), uuid4()
    async with migration_db.begin() as connection:
        await connection.execute(text(
            "INSERT INTO users(id,email,password_hash,role) "
            "VALUES (:id,'legacy@example.com','legacy-test-hash','user')"
        ), {"id": user_id})
        if version >= 2:
            await connection.execute(text(
                "INSERT INTO services(id,slug,name,domain,homepage_url,created_by) "
                "VALUES (:id,'legacy','Legacy','legacy.example.com','https://legacy.example.com',:user)"
            ), {"id": service_id, "user": user_id})
            await connection.execute(text(
                "INSERT INTO service_cards(service_id,status) VALUES (:id,'degraded')"
            ), {"id": service_id})
    await migrate()
    async with migration_db.connect() as connection:
        row = (await connection.execute(text(
            "SELECT id,email,password_hash,role,username FROM users"
        ))).one()
        assert tuple(row) == (user_id, "legacy@example.com", "legacy-test-hash", "user", None)
        assert await connection.scalar(text("SELECT to_regclass('alembic_version')")) is None
        if version >= 2:
            row = (await connection.execute(text(
                "SELECT service_id,slug,status FROM service_overview"
            ))).one()
            assert tuple(row) == (service_id, "legacy", "degraded")


async def test_concurrent_bootstrap_and_repeat(migration_db):
    await asyncio.gather(migrate(), migrate())
    await migrate()
    async with migration_db.connect() as connection:
        assert await connection.scalar(text("SELECT version FROM schema_version")) == 4


async def test_unknown_legacy_version_rolls_back(migration_db):
    async with migration_db.begin() as connection:
        await connection.execute(text("CREATE TABLE alembic_version (version_num text)"))
        await connection.execute(text("INSERT INTO alembic_version VALUES ('future_revision')"))
    with pytest.raises(CalledProcessError):
        await migrate()
    async with migration_db.connect() as connection:
        assert await connection.scalar(text("SELECT version_num FROM alembic_version")) == (
            "future_revision"
        )
        assert await connection.scalar(text("SELECT to_regclass('schema_version')")) is None
