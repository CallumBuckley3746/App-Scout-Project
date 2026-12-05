"""Pure domain tests need neither migrations nor per-test SQL cleanup."""

import pytest


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    yield


@pytest.fixture(autouse=True)
def isolated_data():
    yield
