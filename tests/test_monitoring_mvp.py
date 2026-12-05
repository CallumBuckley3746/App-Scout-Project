import json
import socket
import ssl
import time
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from appscout.db.check import Check
from appscout.db.check_attempt import CheckAttempt
from appscout.db.incident import Incident
from appscout.db.service import Service
from appscout.db.service_card import ServiceCard
from appscout.db.session import create_engine, create_session_factory
from appscout.monitoring.runner import apply, probe, run
from appscout.monitoring.sources import GITHUB, MAX_BYTES, parse_summary, request_https
from tests.monitoring_data import add_targets, summary
from tests.safety import DATABASE_URL


@pytest.fixture
async def factory():
    engine = create_engine(DATABASE_URL)
    try:
        yield create_session_factory(engine)
    finally:
        await engine.dispose()


@pytest.fixture
async def measured(factory):
    await add_targets(factory)
    async with factory() as db:
        check = await db.scalar(select(Check).join(Service).where(Service.slug == "github"))
    return factory, check


async def test_official_attempt_card_incident_recovery_and_restart(measured, client):
    factory, check = measured
    start = datetime.now(UTC) - timedelta(minutes=10)
    for index, indicator in enumerate(["none", "critical", "major", "none"]):
        observation = await probe(check, start + timedelta(seconds=60 * index),
                                  request=lambda *args, value=indicator: summary(value))
        assert await apply(factory, check, observation)
        assert not await apply(factory, check, observation)
        async with factory() as db:
            card = await db.get(ServiceCard, check.service_id)
            assert card.status == ["up", "down", "degraded", "up"][index]
        html = (await client.get("/services/github")).text
        assert ("Right now" in html) == (indicator in {"critical", "major"})
    async with factory() as db:
        incident = (await db.scalars(select(Incident))).one()
        assert incident.source == "status_page" and incident.resolved_at is not None
        assert await db.scalar(select(func.count()).select_from(CheckAttempt)) == 4
        await db.execute(update(Check).where(Check.id != check.id).values(enabled=False))
        await db.commit()
    assert "Up" in (await client.get("/services/github")).text

    async def controlled(item, slot):
        return await probe(item, slot, request=lambda *args: summary())

    await run(factory, once=True, probe_fn=controlled)
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(CheckAttempt)) == 5


@pytest.mark.parametrize("indicator,result,status", [
    ("none", "success", "up"), ("minor", "slow", "degraded"),
    ("major", "slow", "degraded"), ("critical", "failure", "down"),
])
async def test_provider_scope_not_local_latency_decides_status(measured, indicator, result, status):
    factory, check = measured
    check.slow_threshold_ms = 1
    async with factory() as db:
        await db.execute(update(Check).where(Check.id == check.id).values(slow_threshold_ms=1))
        await db.commit()

    def delayed(*args):
        time.sleep(0.02)
        return summary(indicator)

    observation = await probe(check, datetime.now(UTC), request=delayed)
    assert observation.result == result
    await apply(factory, check, observation)
    async with factory() as db:
        assert (await db.get(ServiceCard, check.service_id)).status == status


@pytest.mark.parametrize("error", [TimeoutError(), socket.gaierror(), ssl.SSLError(), ValueError()])
async def test_source_errors_never_create_global_outages(measured, error):
    factory, check = measured

    def failing(*args):
        raise error

    start = datetime.now(UTC) - timedelta(minutes=5)
    for index in range(4):
        observation = await probe(check, start + timedelta(seconds=60 * index), request=failing)
        assert observation.result == "unknown" and observation.vendor_indicator is None
        await apply(factory, check, observation)
    async with factory() as db:
        assert (await db.get(ServiceCard, check.service_id)).status == "unknown"
        assert await db.scalar(select(func.count()).select_from(Incident)) == 0


@pytest.mark.parametrize("code", [301, 403, 429, 500, 503])
async def test_source_http_error_is_unknown_even_for_5xx(measured, code):
    _, check = measured
    observation = await probe(check, datetime.now(UTC), request=lambda *args: (code, b""))
    assert observation.result == "unknown" and observation.http_status == code


@pytest.mark.parametrize("body", [
    b"<html>blocked</html>", b"[]", b"{}", b'{"page":[]}',
    json.dumps({"page": {"id": "wrong"}, "status": {"indicator": "critical"}}).encode(),
    json.dumps({"page": {"id": GITHUB.page_id}, "status": {"indicator": "unexpected"}}).encode(),
    b"x" * (MAX_BYTES + 1),
])
async def test_invalid_or_wrong_service_payload_is_unknown(measured, body):
    _, check = measured
    result = await probe(check, datetime.now(UTC), request=lambda *args: (200, body))
    assert result.result == "unknown"


async def test_unsupported_service_never_uses_local_probes(factory):
    async with factory() as db:
        service = Service(slug="unsupported", name="Unsupported", domain="unsupported.example.com",
                          homepage_url="https://unsupported.example.com/")
        db.add(service)
        await db.flush()
        check = Check(service_id=service.id, kind="http", purpose="primary",
                      url="https://unsupported.example.com/")
        db.add(check)
        await db.commit()

    def forbidden(*args):
        pytest.fail("An unsupported service must not be probed locally")

    observation = await probe(check, datetime.now(UTC), request=forbidden)
    assert observation.result == "unknown"
    assert observation.error_code == "global_source_unavailable"
    await apply(factory, check, observation)
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(Incident)) == 0


@pytest.mark.parametrize("url", ["https://localhost/", "https://169.254.169.254/",
                                 "https://github.com/", GITHUB.url + "?redirect=localhost"])
def test_exact_allowlist_rejects_unapproved_targets(url):
    with pytest.raises(ValueError):
        request_https(url, 1)


def test_public_name_resolving_to_private_ip_is_rejected(monkeypatch):
    monkeypatch.setattr("socket.getaddrinfo", lambda *a, **k: [(None, None, None, None,
                                                            ("169.254.169.254", 443))])
    with pytest.raises(ValueError, match="non_public_dns"):
        request_https(GITHUB.url, 1)


async def test_changed_configuration_discards_inflight_response(measured):
    factory, check = measured
    result = await probe(check, datetime.now(UTC), request=lambda *args: summary())
    async with factory() as db:
        await db.execute(update(Check).where(Check.id == check.id).values(enabled=False))
        await db.commit()
    assert not await apply(factory, check, result)


def test_official_page_identity_and_partial_outage_mapping():
    assert parse_summary(summary("major")[1], GITHUB) == ("minor", "major")


async def test_deadline_does_not_become_a_service_outage(measured):
    _, check = measured
    check.timeout_ms = 100

    def delayed(*args):
        time.sleep(0.2)
        return summary("critical")

    assert (await probe(check, datetime.now(UTC), request=delayed)).result == "unknown"


async def test_source_failure_does_not_falsely_resolve_an_official_incident(measured):
    factory, check = measured
    slot = datetime.now(UTC) - timedelta(minutes=2)
    await apply(factory, check, await probe(check, slot, request=lambda *args: summary("critical")))
    await apply(factory, check, await probe(check, slot + timedelta(seconds=60),
                                         request=lambda *args: (503, b"")))
    async with factory() as db:
        assert (await db.get(ServiceCard, check.service_id)).status == "unknown"
        assert (await db.scalars(select(Incident))).one().resolved_at is None
