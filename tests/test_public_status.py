import socket
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, select, update
from sqlalchemy.engine import Engine

from appscout.db.check import Check
from appscout.db.check_attempt import CheckAttempt
from appscout.db.service import Service
from appscout.db.session import create_engine, create_session_factory
from appscout.monitoring.runner import apply, probe
from tests.monitoring_data import add_targets, summary
from tests.safety import DATABASE_URL

URL = "/api/public/services"
FIELDS = {"slug", "name", "domain", "status", "status_since", "last_checked_at"}


@pytest.fixture
async def catalog(db):
    for slug, domain, name in [
        ("a", "discord.com", "Discord"), ("b", "old.youtube.com", "Hidden"),
        ("c", "github.com", r"Git_100%\Hub"), ("d", "cloudflare.com", "Old"),
        ("e", "www.cloudflare.com", "Cloudflare"), ("f", "notyoutube.com", "Visible"),
    ]:
        db.add(Service(slug=slug, domain=domain, homepage_url="https://" + domain, name=name))
    await db.commit()


async def test_empty_and_openapi(client):
    assert (await client.get(URL)).json() == []
    doc = (await client.get("/openapi.json")).json()
    for path in [URL, URL + "/{slug}"]:
        assert set(doc["paths"][path]) == {"get"}
    assert set(doc["components"]["schemas"]["PublicService"]["properties"]) == FIELDS


@pytest.mark.parametrize("query,slugs", [
    ({"limit": 2, "offset": 1}, ["c", "e"]), ({"offset": 4}, []),
    ({"limit": 100}, ["a", "c", "e", "f"]), ({"q": " cOrD "}, ["a"]),
    ({"q": "GITHUB.COM"}, ["c"]), ({"q": "%"}, ["c"]), ({"q": "_"}, ["c"]),
    ({"q": "\\"}, ["c"]), ({"q": "no result"}, []),
])
async def test_public_listing(client, catalog, query, slugs):
    response = await client.get(URL, params=query)
    assert response.status_code == 200
    assert [row["slug"] for row in response.json()] == slugs
    assert all(set(row) == FIELDS for row in response.json())


@pytest.mark.parametrize("query", [{"limit": 0}, {"limit": 101}, {"offset": -1}])
async def test_invalid_page(client, query):
    assert (await client.get(URL, params=query)).status_code == 422


async def test_detail_and_hidden_services(client, catalog):
    assert (await client.get(URL + "/A")).json() == {
        "slug": "a", "name": "Discord", "domain": "discord.com", "status": "unknown",
        "status_since": None, "last_checked_at": None,
    }
    for slug in ("b", "d", "missing"):
        assert (await client.get(URL + "/" + slug)).status_code == 404
    assert (await client.post(URL)).status_code == 405
    assert (await client.delete(URL + "/a")).status_code == 405


async def test_current_evidence_without_writes_or_probes(client, monkeypatch):
    engine = create_engine(DATABASE_URL)
    factory = create_session_factory(engine)
    try:
        await add_targets(factory)
        async with factory() as db:
            check = await db.scalar(select(Check).join(Service).where(Service.slug == "github"))
        slot = datetime.now(UTC)

        def reject_network(*args, **kwargs):
            pytest.fail("The public feed initiated an external connection")

        def assert_read_only(conn, cursor, statement, params, context, executemany):
            assert statement.lstrip().upper().startswith("SELECT")

        monkeypatch.setattr(socket, "create_connection", reject_network)
        for index, (indicator, status) in enumerate([("none", "up"), ("major", "degraded"),
                                                    ("critical", "down")]):
            observation = await probe(check, slot + timedelta(milliseconds=index),
                                      request=lambda *args, value=indicator: summary(value))
            assert await apply(factory, check, observation)
            event.listen(Engine, "before_cursor_execute", assert_read_only)
            try:
                row = (await client.get(URL + "/github")).json()
                assert (await client.get(URL, params={"q": "github"})).json() == [row]
            finally:
                event.remove(Engine, "before_cursor_execute", assert_read_only)
            assert set(row) == FIELDS and row["status"] == status
            assert datetime.fromisoformat(row["last_checked_at"]) == observation.finished_at
            assert row["status_since"] is not None
        async with factory() as db, db.begin():
            await db.execute(update(CheckAttempt).values(
                started_at=slot - timedelta(minutes=10), finished_at=slot - timedelta(minutes=9),
            ))
        stale = (await client.get(URL + "/github")).json()
        assert stale["status"] == "unknown" and stale["status_since"] is None
        assert 'class="detail unknown"' in (await client.get("/services/github")).text
    finally:
        await engine.dispose()
