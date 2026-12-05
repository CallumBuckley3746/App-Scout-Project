import asyncio

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from tests.safety import (
    DATABASE_URL,
    apply_schema,
    validate_environment,
    verify_database,
)


def pytest_configure(config):
    # Called before collection/import of application modules.
    try:
        validate_environment()
    except RuntimeError as error:
        raise pytest.UsageError(str(error)) from error


@pytest_asyncio.fixture(scope="session", loop_scope="session", autouse=True)
async def migrated_database():
    # Different developers use different Compose projects. Fail instead of letting
    # two pytest processes concurrently truncate the same project's database.
    engine = create_async_engine(DATABASE_URL, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            await verify_database(connection, DATABASE_URL)
            locked = await connection.scalar(text("SELECT pg_try_advisory_lock(731001)"))
            await connection.commit()
            if not locked:
                raise RuntimeError(
                    "Another test run owns this project; use a different ddtest-* name"
                )
            try:
                await asyncio.to_thread(apply_schema, DATABASE_URL)
                yield
            finally:
                await connection.execute(text("SELECT pg_advisory_unlock(731001)"))
                await connection.commit()
    finally:
        await engine.dispose()


@pytest.fixture(autouse=True)
async def isolated_data(migrated_database):
    validate_environment()
    engine = create_async_engine(DATABASE_URL, poolclass=NullPool)

    async def clean():
        # Recheck live identity immediately before every destructive operation.
        async with engine.begin() as connection:
            await verify_database(connection, DATABASE_URL)
            await connection.execute(text("TRUNCATE services, users RESTART IDENTITY CASCADE"))

    try:
        await clean()
        yield
    finally:
        try:
            await clean()
        finally:
            await engine.dispose()


@pytest.fixture
async def db():
    engine = create_async_engine(DATABASE_URL, poolclass=NullPool)
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            yield session
    finally:
        await engine.dispose()


@pytest.fixture
async def client():
    validate_environment()
    from appscout.config import Settings
    from appscout.main import create_app

    settings = Settings(
        _env_file=None, database_url=DATABASE_URL,
        admin_email="admin@test.example.com", admin_password="test-admin-password-123",
        cookie_secure=False, session_ttl_seconds=3600,
    )
    app = create_app(settings)
    # Exercise the actual lifespan/bootstrap, exclusively against the guarded test DB.
    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver",
            follow_redirects=False,
        ) as instance:
            yield instance


@pytest.fixture
async def admin(client):
    response = await client.post("/api/auth/login", json={
        "email": "admin@test.example.com", "password": "test-admin-password-123",
    })
    assert response.status_code == 200
    return client


@pytest.fixture
def service_form():
    return dict(
        name="Alpha Monitor", slug="alpha", domain="alpha.example.com",
        homepage_url="https://alpha.example.com", company_name="Alpha", description="Fixture",
    )


@pytest.fixture
def check_form():
    return dict(
        kind="http", purpose="primary", url="https://alpha.example.com/health",
        interval_seconds="60", timeout_ms="5000", slow_threshold_ms="2000",
        failure_threshold="3", recovery_threshold="2", enabled="on",
    )
