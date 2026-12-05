import codecs
import csv
import re
from datetime import UTC, datetime
from io import StringIO

import pytest
from sqlalchemy import select

from appscout.db.check import Check
from appscout.db.service import Service
from appscout.db.service_card import ServiceCard
from appscout.db.session import create_engine, create_session_factory
from appscout.monitoring.runner import apply, probe
from tests.monitoring_data import add_targets, summary
from tests.safety import DATABASE_URL

PATH = "/admin/export.csv"
HEADER = ["Name", "Slug", "Domain", "Company", "Status", "Last checked"]


def read_rows(response):
    assert response.status_code == 200
    assert response.content.startswith(codecs.BOM_UTF8)
    stream = StringIO(response.content.decode("utf-8-sig"), newline="")
    return list(csv.reader(stream, delimiter=";"))


async def test_empty_download_and_headers(admin):
    assert f'href="{PATH}"' in (await admin.get("/admin")).text
    response = await admin.get(PATH)
    assert read_rows(response) == [HEADER]
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["cache-control"] == "no-store"
    assert re.fullmatch(r'attachment; filename="services-\d{4}-\d{2}-\d{2}\.csv"',
                        response.headers["content-disposition"])


async def test_guest_and_member_cannot_download(client):
    guest = await client.get(PATH)
    assert guest.status_code == 303 and guest.headers["location"] == "/login?next=" + PATH
    credentials = {"email": "member@example.com", "password": "member-password-123"}
    assert (await client.post("/api/auth/register", json=credentials)).status_code == 201
    assert (await client.post("/api/auth/login", json=credentials)).status_code == 200
    member = await client.get(PATH)
    assert member.status_code == 403
    for response in (guest, member):
        assert "content-disposition" not in response.headers


@pytest.mark.parametrize("formula", ["=1+1", " +1", "-1", "@SUM(1)", "\t=1", "\n=1", "\uff1d1"])
async def test_literal_cells_and_read_only_catalog(admin, db, formula):
    company = '\u041c\u0438\u0440, "Labs";\r\nNorth'
    service = Service(name=formula, company_name=company, slug="alpha", domain="alpha.test",
                      homepage_url="https://alpha.test")
    db.add(service)
    await db.commit()
    assert read_rows(await admin.get(PATH)) == [
        HEADER, ["'" + formula, "alpha", "alpha.test", company, "unknown", ""],
    ]
    await db.refresh(service)
    assert (service.name, service.company_name) == (formula, company)


@pytest.mark.parametrize("indicator,status", [("none", "up"), ("major", "degraded"),
                                             ("critical", "down")])
async def test_export_uses_confirmed_status_and_timestamp(admin, indicator, status):
    engine = create_engine(DATABASE_URL)
    factory = create_session_factory(engine)
    try:
        await add_targets(factory)
        async with factory() as db:
            check = await db.scalar(select(Check).join(Service).where(Service.slug == "github"))
        observation = await probe(
            check, datetime.now(UTC), request=lambda *args: summary(indicator),
        )
        assert await apply(factory, check, observation)
        async with factory() as db, db.begin():
            discord = await db.scalar(select(Service).where(Service.slug == "discord"))
            db.add(ServiceCard(service_id=discord.id, status="up"))
            discord.company_name = "=1"
        rows = read_rows(await admin.get(PATH))
        assert rows[0] == HEADER
        by_slug = {row[1]: row for row in rows[1:]}
        assert by_slug["github"][4] == status
        assert datetime.fromisoformat(by_slug["github"][5]) == observation.finished_at
        assert by_slug["discord"][3:] == ["'=1", "unknown", ""]
    finally:
        await engine.dispose()
