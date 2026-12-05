from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from appscout.config import Settings
from appscout.db.check import Check
from appscout.db.check_attempt import CheckAttempt
from appscout.db.incident import Incident
from appscout.db.service import Service
from appscout.db.service_card import ServiceCard
from appscout.db.session import create_engine, create_session_factory
from appscout.monitoring.runner import apply, probe
from appscout.monitoring.simulation import change_simulation
from appscout.monitoring.sources import GITHUB
from tests.monitoring_data import add_targets, summary
from tests.safety import DATABASE_URL


@pytest.fixture
async def measured():
    engine = create_engine(DATABASE_URL)
    factory = create_session_factory(engine)
    try:
        await add_targets(factory)
        async with factory() as db:
            check = await db.scalar(select(Check).join(Service).where(Service.slug == "github"))
        await apply(factory, check, await probe(
            check, datetime.now(UTC) - timedelta(minutes=5), request=lambda *args: summary(),
        ))
        yield factory, check
    finally:
        await engine.dispose()


async def snapshot(client, slug="github"):
    response = await client.get("/monitoring/snapshot", params={"slug": slug})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    return response.json()["services"][0]


async def test_polling_reads_real_global_evidence_and_ignores_old_overlay(measured, client):
    factory, check = measured
    async with factory() as db:
        settings = Settings(deployment_mode="local", demo_simulation_enabled=True)
        await change_simulation(db, settings, "github", "down")
    shown = await snapshot(client)
    assert shown["status"] == shown["real_status"] == "up"
    assert not shown["simulation"] and shown["simulation_token"] is None
    assert shown["source_url"] == GITHUB.url
    assert shown == await snapshot(client)
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(CheckAttempt)) == 1
        assert await db.scalar(select(func.count()).select_from(Incident)) == 1


async def test_only_affected_official_service_changes(measured, client):
    factory, check = measured
    before = {slug: await snapshot(client, slug) for slug in ("github", "discord", "reddit")}
    await apply(factory, check, await probe(
        check, datetime.now(UTC), request=lambda *args: summary("critical"),
    ))
    assert (await snapshot(client))["status"] == "down"
    for slug in ("discord", "reddit"):
        assert await snapshot(client, slug) == before[slug]
        assert before[slug]["status"] == "unknown"


@pytest.mark.parametrize("slug", ["discord", "reddit"])
async def test_unmeasured_global_status_is_unknown(measured, client, slug):
    shown = await snapshot(client, slug)
    assert shown["status"] == "unknown" and shown["source_url"] is not None
    assert shown["reason"] == "Global status source unavailable"


async def test_stale_evidence_is_unknown_in_html_and_snapshot(measured, client):
    factory, _ = measured
    async with factory() as db:
        await db.execute(update(CheckAttempt).values(
            started_at=datetime.now(UTC) - timedelta(minutes=10),
            finished_at=datetime.now(UTC) - timedelta(minutes=9),
        ))
        await db.commit()
    stale = await snapshot(client)
    assert stale["status"] == "unknown" and stale["status_since"] is None
    assert 'class="detail unknown"' in (await client.get("/services/github")).text
    assert 'class="card unknown"' in (await client.get("/?q=github")).text


async def test_changed_configuration_invalidates_cached_global_status(measured, client):
    factory, check = measured
    async with factory() as db:
        await db.execute(update(Check).where(Check.id == check.id).values(timeout_ms=6000))
        await db.commit()
    assert (await snapshot(client))["status"] == "unknown"


async def test_legacy_local_down_is_not_global_down_and_history_is_preserved(measured, client):
    factory, check = measured
    async with factory() as db:
        await db.execute(update(CheckAttempt).values(detail={}))
        await db.execute(update(ServiceCard).values(status="down"))
        db.add(Incident(
            service_id=check.service_id, source="detector", status="down",
            title="Previously imported local-probe failure",
            opened_at=datetime.now(UTC),
        ))
        await db.commit()
    assert (await snapshot(client))["status"] == "unknown"
    html = (await client.get("/services/github")).text
    assert 'class="detail unknown"' in html
    assert "Right now" not in html and "legacy local probe" in html
    assert "Previously imported local-probe failure" in html
    assert "Previously imported local-probe failure" not in (await client.get("/?q=github")).text
    assert 'class="card unknown"' in (await client.get("/?q=github")).text
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(Incident)) == 1


async def test_snapshot_bounds_missing_and_empty(measured, client):
    assert (await client.get("/monitoring/snapshot")).json() == {"services": []}
    assert (await client.get("/monitoring/snapshot", params={"slug": "missing"})).json() == {
        "services": [],
    }
    assert (await client.get("/monitoring/snapshot", params={"slug": "x" * 65})).status_code == 422
    oversized = await client.get("/monitoring/snapshot", params=[("slug", "github")] * 201)
    assert oversized.status_code == 422


async def test_shared_routes_assets_and_english_only_ui(measured, client):
    for url in ("/", "/?q=github", "/services/github"):
        response = await client.get(url)
        assert response.status_code == 200
        assert 'href="/static/monitoring.css"' in response.text
        assert 'src="/static/monitoring.js" defer' in response.text
        assert "simulation-label" not in response.text
    for url in ("/static/monitoring.css", "/static/monitoring.js", "/health"):
        assert (await client.get(url)).status_code == 200
    assert "/monitoring/snapshot" not in (await client.get("/openapi.json")).json()["paths"]
