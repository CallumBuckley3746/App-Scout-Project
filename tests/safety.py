"""Fail closed before imports of the app, network access, migration or cleanup."""

import asyncio
import os
import re
import subprocess
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

DATABASE_URL = (
    "postgresql+asyncpg://downdetector_test:test-only-db-password"
    "@pg-test:5432/downdetector_test"
)
MIGRATION_URL = DATABASE_URL.rsplit("/", 1)[0] + "/downdetector_migrations_test"
ROOT = Path(__file__).resolve().parents[1]
MARKER = "DownDetector isolated tests only"


def validate_environment(env=None):
    env = os.environ if env is None else env
    if (
        env.get("TEST_ISOLATED") != "1"
        or not re.fullmatch(r"ddtest-[a-z0-9][a-z0-9_-]*", env.get("TEST_PROJECT", ""))
        or env.get("DATABASE_URL") != DATABASE_URL
    ):
        raise RuntimeError(
            "Unsafe test environment: use the standalone docker-compose.test.yml "
            "with a ddtest-* project; production/custom DSNs are forbidden."
        )


async def verify_database(connection, url):
    validate_environment()
    if url not in {DATABASE_URL, MIGRATION_URL}:
        raise RuntimeError("Database is not an approved test target")
    expected = url.rsplit("/", 1)[1]
    row = (
        await connection.execute(text(
            "SELECT current_database(), current_user, "
            "shobj_description(oid, 'pg_database') "
            "FROM pg_database WHERE datname=current_database()"
        ))
    ).one()
    if tuple(row) != (expected, "downdetector_test", MARKER):
        raise RuntimeError("Test database ownership/marker check failed; refusing mutation")


async def verify_target(url):
    validate_environment()
    if url not in {DATABASE_URL, MIGRATION_URL}:
        raise RuntimeError("Database is not an approved test target")
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            await verify_database(connection, url)
    finally:
        await engine.dispose()


def apply_schema(url):
    asyncio.run(verify_target(url))
    subprocess.run(
        ["psql", "-X", "-d", url.replace("postgresql+asyncpg://", "postgresql://", 1),
         "-f", str(ROOT / "schema/schema.sql")],
        check=True, stdout=subprocess.DEVNULL,
    )
