import os

import pytest

from tests import safety


@pytest.mark.parametrize("overrides", [
    {"DATABASE_URL": "postgresql+asyncpg://downdetector:downdetector@postgres/downdetector"},
    {"DATABASE_URL": safety.MIGRATION_URL},
    {"DATABASE_URL": safety.DATABASE_URL + "?host=postgres"},
    {"TEST_PROJECT": "appscout"}, {"TEST_PROJECT": ""}, {"TEST_ISOLATED": "0"},
])
def test_environment_guard_rejects_unsafe_values(overrides):
    with pytest.raises(RuntimeError, match="Unsafe test environment"):
        safety.validate_environment({**os.environ, **overrides})


def test_environment_guard_accepts_current_test_project():
    safety.validate_environment()


async def test_custom_database_is_rejected_before_connection(monkeypatch):
    def forbidden_engine(*args, **kwargs):
        pytest.fail("Connection attempted before the safety guard")

    monkeypatch.setattr(safety, "create_async_engine", forbidden_engine)
    with pytest.raises(RuntimeError, match="approved test target"):
        await safety.verify_target("postgresql+asyncpg://postgres/production")


async def test_database_without_marker_is_rejected():
    class FakeResult:
        def one(self):
            return "downdetector_test", "downdetector_test", None

    class UnmarkedConnection:
        async def execute(self, statement):
            return FakeResult()

    with pytest.raises(RuntimeError, match="ownership/marker"):
        await safety.verify_database(UnmarkedConnection(), safety.DATABASE_URL)
