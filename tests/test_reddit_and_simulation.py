import asyncio
import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from appscout.catalog.incident_history import incident_rows
from appscout.config import Settings
from appscout.db.check import Check
from appscout.db.check_attempt import CheckAttempt
from appscout.db.incident import Incident
from appscout.db.service import Service
from appscout.db.session import create_engine, create_session_factory
from appscout.main import create_app
from appscout.monitoring.catalog_policy import (
    RETIRED_DOMAINS,
    RETIRED_EXACT_DOMAINS,
    is_retired,
)
from appscout.monitoring.runner import apply, probe, run
from appscout.monitoring.simulation import change_simulation
from appscout.monitoring.sources import (
    DISCORD,
    GITHUB,
    NOTION,
    REDDIT,
    parse_incidents,
    source_for,
)
from tests.monitoring_data import add_targets, summary
from tests.safety import DATABASE_URL


def configured(**overrides):
    return Settings(_env_file=None, database_url=DATABASE_URL,
                    admin_email="admin@test.example.com", admin_password="test-admin-password-123",
                    **overrides)


def incidents(items, page_id=REDDIT.page_id):
    return 200, json.dumps({"page": {"id": page_id}, "incidents": items}).encode()


def reddit_reply(url, timeout):
    return incidents([]) if url == REDDIT.incidents_url else summary(source=REDDIT)


@pytest.fixture
async def monitored():
    engine = create_engine(DATABASE_URL)
    factory = create_session_factory(engine)
    try:
        await add_targets(factory)
        async with factory() as db:
            check = await db.scalar(select(Check).join(Service).where(Service.slug == "reddit"))
        await apply(factory, check, await probe(
            check, datetime.now(UTC) - timedelta(minutes=3), request=reddit_reply,
        ))
        yield factory, check
    finally:
        await engine.dispose()


@pytest.fixture
async def demo(monitored):
    settings = configured(deployment_mode="local", demo_simulation_enabled=True)
    app = create_app(settings)
    async with app.router.lifespan_context(app), AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver",
    ) as client:
        yield client, settings, *monitored


async def snapshot(client, slug="reddit"):
    response = await client.get("/monitoring/snapshot", params={"slug": slug})
    assert response.status_code == 200
    return response.json()["services"][0]


async def test_reddit_status_and_active_context_are_independent_of_closed_history(monitored):
    factory, check = monitored
    requests = []

    def reply(url, timeout):
        requests.append(url)
        if url == REDDIT.url:
            return summary(source=REDDIT)
        return incidents([
            {"id": "old", "name": "Past outage", "status": "resolved", "impact": "critical"},
            {"id": "current", "name": "Partial login issue",
             "status": "monitoring", "impact": "minor"},
        ])

    result = await probe(check, datetime.now(UTC), request=reply)
    assert requests == [REDDIT.url, REDDIT.incidents_url]
    assert result.result == "success" and result.vendor_indicator == "none"
    assert [item["id"] for item in result.detail["official_incidents"]] == ["current"]
    await apply(factory, check, result)
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(Incident)) == 0


@pytest.mark.parametrize("failure", ["http", "timeout", "invalid", "wrong_page"])
async def test_reddit_context_failure_does_not_invent_an_outage(monitored, failure):
    _, check = monitored

    def reply(url, timeout):
        if url == REDDIT.url:
            return summary(source=REDDIT)
        if failure == "timeout":
            raise TimeoutError()
        if failure == "wrong_page":
            return incidents([], "another_service")
        return (503, b"") if failure == "http" else (200, b"invalid")

    result = await probe(check, datetime.now(UTC), request=reply)
    assert result.result == "success"
    assert result.detail["incidents_error"] == "incident_context_unavailable"


def test_incident_context_is_bounded_and_not_an_outage_signal():
    items = [{"id": f"incident_{i}", "name": "X" * 1000,
              "status": "identified", "impact": "critical"} for i in range(20)]
    context = parse_incidents(incidents(items)[1], REDDIT)
    assert len(context) == 3 and all(len(item["name"]) == 160 for item in context)


async def test_retired_services_are_hidden_not_probed_and_history_is_preserved(monitored, client):
    factory, _ = monitored
    retired_ids = []
    domains = RETIRED_DOMAINS | RETIRED_EXACT_DOMAINS
    async with factory() as db, db.begin():
        for domain in sorted(domains):
            service = Service(slug="retired-" + domain.split(".")[0], name=domain, domain=domain,
                              homepage_url=f"https://{domain}/")
            db.add(service)
            await db.flush()
            retired_ids.append(service.id)
            db.add(Check(service_id=service.id, kind="http", purpose="primary",
                         url=f"https://{domain}/"))
            db.add(Incident(service_id=service.id, source="detector", status="down",
                            title="Retained historical evidence", opened_at=datetime.now(UTC)))
    seen = []

    async def controlled(check, slot):
        seen.append(check.service_id)
        source = source_for(check.url)
        return await probe(check, slot, request=lambda url, timeout:
                           incidents([]) if url == REDDIT.incidents_url else summary(source=source))

    await run(factory, once=True, probe_fn=controlled)
    assert not set(seen).intersection(retired_ids)
    html = (await client.get("/")).text
    assert 'href="/services/cloudflare"' in html
    assert (await client.get("/services/cloudflare")).status_code == 200
    for domain in domains:
        slug = "retired-" + domain.split(".")[0]
        assert f'href="/services/{slug}"' not in html
        assert (await client.get(f"/services/{slug}")).status_code == 404
        assert (await client.get("/monitoring/snapshot", params={"slug": slug})).json() == {
            "services": [],
        }
        assert f'href="/services/{slug}"' not in (await client.get("/", params={"q": domain})).text
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(Service)) == 4 + len(domains)
        assert await db.scalar(select(func.count()).select_from(Incident).where(
            Incident.service_id.in_(retired_ids),
        )) == len(domains)


def test_retired_domain_matching_includes_subdomains_but_not_similar_names():
    root = next(iter(RETIRED_DOMAINS))
    assert is_retired(root.upper() + ".") and is_retired("www." + root)
    assert not is_retired("not" + root) and not is_retired(root + ".example.com")
    assert is_retired("CLOUDFLARE.COM.")
    assert not is_retired("www.cloudflare.com")


@pytest.mark.parametrize("url,source", [
    ("https://github.com", GITHUB), ("https://discord.com", DISCORD),
    ("https://www.notion.so", NOTION), (NOTION.url, NOTION),
])
async def test_legacy_homepages_use_verified_global_sources(monitored, client, url, source):
    factory, check = monitored
    async with factory() as db, db.begin():
        stored = await db.get(Check, check.id)
        stored.url, stored.kind = url, "http"
        await db.flush()
        check = stored
    requested = []

    def reply(target, timeout):
        requested.append(target)
        return summary(source=source)

    assert await apply(factory, check, await probe(check, datetime.now(UTC), request=reply))
    assert requested == [source.url]
    shown = await snapshot(client)
    assert shown["real_status"] == "up" and shown["source_url"] == source.url


@pytest.mark.parametrize("indicator,result", [
    ("none", "success"), ("major", "slow"), ("critical", "failure"),
])
async def test_notion_overall_status_requires_correct_page_identity(monitored, indicator, result):
    _, check = monitored
    check.url = NOTION.url
    observation = await probe(check, datetime.now(UTC),
                              request=lambda *args: summary(indicator, NOTION))
    assert observation.result == result
    wrong_page = await probe(check, datetime.now(UTC), request=lambda *args: summary())
    assert wrong_page.result == "unknown"


async def test_simulation_reset_preserves_real_reddit_data_and_other_cards(demo):
    client, settings, factory, _ = demo
    others = {slug: await snapshot(client, slug) for slug in ("github", "cloudflare")}
    async with factory() as db:
        await change_simulation(db, settings, "reddit", "down", 120)
    first = await snapshot(client)
    assert first["status"] == "down" and first["real_status"] == "up" and first["simulation"]
    assert first == await snapshot(client)
    for slug, value in others.items():
        assert await snapshot(client, slug) == value
    async with factory() as db:
        await change_simulation(db, settings, "reddit")
        assert await db.scalar(select(func.count()).select_from(CheckAttempt)) == 1
        assert await db.scalar(select(func.count()).select_from(Incident)) == 1
    restored = await snapshot(client)
    assert restored["status"] == "up" and not restored["simulation"]


async def test_actual_ttl_expires_and_official_checks_continue_under_override(demo):
    client, settings, factory, check = demo
    async with factory() as db:
        await change_simulation(db, settings, "reddit", "degraded", 1)
    assert (await snapshot(client))["status"] == "degraded"
    def reply(url, timeout):
        return incidents([]) if url == REDDIT.incidents_url else summary("critical", REDDIT)

    result = await probe(check, datetime.now(UTC), request=reply)
    await apply(factory, check, result)
    assert (await snapshot(client))["real_status"] == "down"
    await asyncio.sleep(1.1)
    shown = await snapshot(client)
    assert shown["status"] == "down" and not shown["simulation"]
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(CheckAttempt)) == 2
        assert await db.scalar(select(func.count()).select_from(Incident)) == 2


@pytest.mark.parametrize("mode,enabled", [("public", True), ("public", False), ("local", False)])
async def test_simulation_gate_is_fail_closed(monitored, mode, enabled):
    factory, _ = monitored
    async with factory() as db:
        with pytest.raises(ValueError, match="Simulation requires"):
            await change_simulation(db, configured(
                deployment_mode=mode, demo_simulation_enabled=enabled,
            ), "reddit", "down")


@pytest.mark.parametrize("status,ttl", [("up", 120), ("down", 0), ("degraded", 3601)])
async def test_invalid_overlay_is_rejected(demo, status, ttl):
    _, settings, factory, _ = demo
    async with factory() as db:
        with pytest.raises(ValueError):
            await change_simulation(db, settings, "reddit", status, ttl)


async def test_public_mode_ignores_a_valid_local_overlay(demo, client):
    _, settings, factory, _ = demo
    async with factory() as db:
        await change_simulation(db, settings, "reddit", "down")
    assert (await snapshot(client))["status"] == "up"
    assert not (await snapshot(client))["simulation"]


async def test_override_lookup_failure_does_not_falsely_restore_real_status(demo, monkeypatch):
    client, settings, factory, _ = demo
    async with factory() as db:
        await change_simulation(db, settings, "reddit", "down")

    async def unavailable(*args, **kwargs):
        raise SQLAlchemyError("isolated failure")

    with monkeypatch.context() as patch:
        patch.setattr("appscout.api.monitoring.active_overrides", unavailable)
        response = await client.get("/monitoring/snapshot", params={"slug": "reddit"})
        assert response.status_code == 503
    assert (await snapshot(client))["status"] == "down"


async def test_cli_simulate_reset_and_public_refusal(demo):
    client, _, _, _ = demo
    command = [sys.executable, "-m", "appscout.devtools"]
    env = {**os.environ, "DEPLOYMENT_MODE": "local", "DEMO_SIMULATION_ENABLED": "true"}
    for args, expected in [(["simulate", "reddit", "down", "--ttl", "120"], "down"),
                           (["reset", "reddit"], "up")]:
        result = await asyncio.to_thread(subprocess.run, [*command, *args], env=env,
                                         capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        assert (await snapshot(client))["status"] == expected
    result = await asyncio.to_thread(subprocess.run, [*command, "simulate", "reddit", "down"],
                                     env={**env, "DEPLOYMENT_MODE": "public"},
                                     capture_output=True, text=True)
    assert result.returncode != 0 and "Simulation disabled" in result.stderr


async def test_manual_history_tracks_reset_ttl_and_repeat(demo):
    client, settings, factory, _ = demo
    async with factory() as db:
        service = await db.scalar(select(Service).where(Service.slug == "reddit"))
        await change_simulation(db, settings, "reddit", "down", 120)
        rows = await incident_rows(db, service.id, limit=20, state="active")
        assert len(rows) == 1 and rows[0].status == "down" and rows[0].resolved_at is None
        assert len(await incident_rows(db, service.id, limit=20, state="resolved")) == 0
        await change_simulation(db, settings, "reddit", "degraded", 1)
        active = await incident_rows(db, service.id, limit=20, state="active")
        resolved = await incident_rows(db, service.id, limit=20, state="resolved")
        assert len(active) == 1 and active[0].status == "degraded"
        assert len(resolved) == 1 and resolved[0].status == "down"
        assert "Active" in (await client.get("/services/reddit/incidents?state=active")).text
    await asyncio.sleep(1.1)
    async with factory() as db:
        assert len(await incident_rows(db, service.id, limit=20, state="active")) == 0
        assert len(await incident_rows(db, service.id, limit=20, state="resolved")) == 2
        await change_simulation(db, settings, "reddit", "down", 120)
        await change_simulation(db, settings, "reddit")
        assert len(await incident_rows(db, service.id, limit=20, state="active")) == 0
        assert len(await incident_rows(db, service.id, limit=20, state="resolved")) == 3
