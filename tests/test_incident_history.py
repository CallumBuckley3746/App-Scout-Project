import re
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import select

from appscout.db.incident import Incident
from appscout.db.service import Service


@pytest.fixture
async def history(db):
    for slug, domain in (("alpha", "alpha.example"), ("beta", "beta.example"),
                         ("empty", "empty.example"), ("retired", "spotify.com")):
        service = Service(slug=slug, name=slug.title(), domain=domain,
                          homepage_url=f"https://{domain}")
        db.add(service)
        await db.flush()
        start = datetime(2026, 1, 1, tzinfo=UTC)
        if slug == "alpha":
            db.add(Incident(service_id=service.id, title="Old active incident", status="down",
                            source="status_page", external_id="old", opened_at=start))
            for i in range(1, 23):
                opened = start + timedelta(hours=(i + 1) // 2)
                db.add(Incident(id=UUID(int=i), service_id=service.id, title=f"Episode {i}",
                                status="degraded", source="detector", opened_at=opened,
                                resolved_at=opened + timedelta(minutes=1)))
        elif slug == "beta":
            db.add(Incident(service_id=service.id, title="Other service", status="down",
                            source="detector", opened_at=start))
    await db.commit()


@pytest.mark.parametrize("state", ["all", "resolved"])
async def test_history_pages(client, history, state):
    path = "/services/alpha/incidents"
    first = await client.get(path, params={"state": state})
    second = await client.get(path, params={"state": state, "page": 2})
    assert first.status_code == second.status_code == 200
    assert 'Alpha incident history' in first.text
    assert f'?state={state}&amp;page=2' in first.text
    assert f'?state={state}&amp;page=1' in second.text
    assert 'rel="next"' not in second.text
    assert re.findall(r"Episode (\d+)", first.text) == [str(n) for n in range(22, 2, -1)]
    assert re.findall(r"Episode (\d+)", second.text) == ["2", "1"]
    assert ("Old active incident" in second.text) == (state == "all")
    assert "Other service" not in first.text + second.text
    assert "legacy local probe" in first.text and "Resolved ·" in first.text


async def test_history_active_is_read_only(client, history, db):
    snapshot = select(Incident.__table__).order_by(Incident.id)
    before = (await db.execute(snapshot)).all()
    response = await client.get("/services/alpha/incidents?state=active")
    assert response.status_code == 200
    assert "Old active incident" in response.text and "official status" in response.text
    assert "Episode" not in response.text and "Other service" not in response.text
    assert (await db.execute(snapshot)).all() == before


@pytest.mark.parametrize("path,code", [
    ("empty/incidents", 200), ("empty/incidents?page=2", 404),
    ("beta/incidents?state=resolved", 200),
    ("absent/incidents", 404), ("retired/incidents", 404), ("alpha/incidents?page=3", 404),
    ("alpha/incidents?page=9999999999999999999999", 404),
    ("alpha/incidents?page=0", 422), ("alpha/incidents?page=x", 422),
    ("alpha/incidents?state=other", 422),
])
async def test_history_boundaries(client, history, path, code):
    response = await client.get("/services/" + path)
    assert response.status_code == code
    if code == 200:
        assert "No incidents match this filter." in response.text


async def test_card_keeps_old_active_incident_and_limits_preview(client, history, monkeypatch):
    async def confirmed_status(session, slugs):
        return {"alpha": {"status": "down"}}

    monkeypatch.setattr("appscout.catalog.read.global_statuses", confirmed_status)
    response = await client.get("/services/alpha")
    assert response.status_code == 200
    assert 'href="/services/alpha/incidents"' in response.text
    assert "Right now" in response.text and "Old active incident" in response.text
    assert re.findall(r"Episode (\d+)", response.text) == ["22", "21", "20", "19", "18"]
