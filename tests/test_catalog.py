from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from appscout.catalog.errors import CatalogError
from appscout.catalog.fields import parse_service_form
from appscout.catalog.write import create_service
from appscout.db.check import Check
from appscout.db.service import Service
from appscout.db.user import User


async def add_service(admin, form):
    response = await admin.post("/admin/services/new", data=form)
    assert response.status_code == 303, response.text


async def test_empty_catalog(client):
    response = await client.get("/")
    assert response.status_code == 200
    assert "The catalog is empty" in response.text


async def test_service_crud(admin, service_form, db):
    await add_service(admin, service_form)
    assert (await admin.get("/services/alpha")).status_code == 200
    assert 'href="/services/alpha"' in (await admin.get("/")).text
    assert (await admin.get("/admin/services/alpha")).status_code == 200
    response = await admin.post(
        "/admin/services/alpha", data={**service_form, "name": "Changed", "slug": "renamed"},
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/services/renamed"
    assert "Changed" in (await admin.get("/services/renamed")).text
    assert (await admin.get("/services/alpha")).status_code == 404
    assert (await admin.post("/admin/services/renamed/delete")).status_code == 303
    assert (await admin.get("/services/renamed")).status_code == 404
    assert await db.scalar(select(func.count()).select_from(Service)) == 0


@pytest.mark.parametrize("changes", [
    {"name": ""}, {"slug": ""}, {"domain": ""}, {"homepage_url": ""},
    {"slug": "bad slug"}, {"domain": "https://example.com"},
    {"homepage_url": "http://alpha.example.com"},
    {"homepage_url": "https://127.0.0.1"},
    {"homepage_url": "https://localhost"},
])
async def test_service_validation(admin, service_form, db, changes):
    response = await admin.post("/admin/services/new", data={**service_form, **changes})
    assert response.status_code == 400
    assert await db.scalar(select(func.count()).select_from(Service)) == 0


@pytest.mark.parametrize("changes", [
    {"domain": "different.example.com"}, {"slug": "different"},
])
async def test_service_unique_slug_and_domain(admin, service_form, changes, db):
    await add_service(admin, service_form)
    assert (await admin.post(
        "/admin/services/new", data={**service_form, **changes},
    )).status_code == 400
    assert await db.scalar(select(func.count()).select_from(Service)) == 1


async def test_check_crud(admin, service_form, check_form, db):
    await add_service(admin, service_form)
    assert (await admin.post("/admin/services/alpha/checks", data=check_form)).status_code == 303
    check = await db.scalar(select(Check))
    check_id = check.id
    response = await admin.post(
        f"/admin/services/alpha/checks/{check_id}",
        data={**check_form, "interval_seconds": "120", "url": "https://alpha.example.com/new"},
    )
    assert response.status_code == 303
    await db.refresh(check)
    assert check.interval_seconds == 120
    assert check.url.endswith("/new")
    assert (await admin.post(f"/admin/services/alpha/checks/{check_id}/delete")).status_code == 303
    await db.rollback()
    assert await db.scalar(select(func.count()).select_from(Check)) == 0


@pytest.mark.parametrize("changes", [
    {"url": "https://alpha.example.com/second"}, {"purpose": "extra"},
])
async def test_unique_primary_and_target(admin, service_form, check_form, changes, db):
    await add_service(admin, service_form)
    await admin.post("/admin/services/alpha/checks", data=check_form)
    response = await admin.post(
        "/admin/services/alpha/checks", data={**check_form, **changes},
    )
    assert response.status_code == 400
    assert await db.scalar(select(func.count()).select_from(Check)) == 1


@pytest.mark.parametrize("changes", [
    {"kind": "invalid"}, {"purpose": "invalid"}, {"url": ""},
    {"url": "https://192.168.1.1"}, {"interval_seconds": "29"},
    {"interval_seconds": "abc"}, {"timeout_ms": "99"},
    {"slow_threshold_ms": "5000"}, {"failure_threshold": "0"},
    {"recovery_threshold": "21"}, {"kind": "breach", "purpose": "primary"},
])
async def test_check_validation(admin, service_form, check_form, changes, db):
    await add_service(admin, service_form)
    response = await admin.post("/admin/services/alpha/checks", data={**check_form, **changes})
    assert response.status_code == 400
    assert await db.scalar(select(func.count()).select_from(Check)) == 0


@pytest.mark.parametrize("method,path", [
    ("get", "/services/missing"), ("get", "/admin/services/missing"),
    ("post", "/admin/services/missing/delete"),
    ("post", "/admin/services/alpha/checks/{id}/delete"),
])
async def test_missing_objects(admin, service_form, method, path):
    await add_service(admin, service_form)
    response = await getattr(admin, method)(path.format(id=uuid4()))
    assert response.status_code == 404


async def test_missing_update_and_check_owner(admin, service_form, check_form, db):
    await add_service(admin, service_form)
    assert (await admin.post(
        "/admin/services/missing", data=service_form,
    )).status_code == 404
    assert (await admin.post(
        "/admin/services/missing/checks", data=check_form,
    )).status_code == 404
    assert (await admin.post(
        f"/admin/services/alpha/checks/{uuid4()}", data=check_form,
    )).status_code == 404
    await admin.post("/admin/services/alpha/checks", data=check_form)
    check = await db.scalar(select(Check))
    await add_service(admin, {
        **service_form, "name": "Beta", "slug": "beta", "domain": "beta.example.com",
    })
    assert (await admin.post(
        f"/admin/services/beta/checks/{check.id}/delete",
    )).status_code == 404
    await db.refresh(check)


async def test_database_error_rolls_back_and_session_remains_usable(admin, service_form, db):
    await add_service(admin, service_form)
    actor_id = await db.scalar(select(User.id).where(User.role == "admin"))
    with pytest.raises(CatalogError):
        await create_service(db, actor_id, parse_service_form(**service_form))
    assert not db.in_transaction()
    await create_service(db, actor_id, parse_service_form(
        **{**service_form, "slug": "beta", "domain": "beta.example.com"},
    ))
    assert await db.scalar(select(func.count()).select_from(Service)) == 2


async def test_database_check_constraints_enforced(admin, service_form, db):
    await add_service(admin, service_form)
    service = await db.scalar(select(Service))
    db.add(Check(
        service_id=service.id, kind="http", purpose="primary", url="https://alpha.example.com",
        interval_seconds=1,
    ))
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()
    assert await db.scalar(select(func.count()).select_from(Check)) == 0


@pytest.mark.parametrize("query,expected", [
    ("Alpha", {"alpha"}), ("aLpHa", {"alpha"}),
    ("alpha.example.com", {"alpha"}), ("EXAMPLE.COM", {"alpha", "beta"}),
    ("  Alpha  ", {"alpha"}), ("not-found", set()),
    ("%", set()), ("_", set()), ("' OR 1=1 --", set()),
])
async def test_search_name_domain_and_literal_input(admin, service_form, query, expected):
    await add_service(admin, service_form)
    await add_service(admin, {
        **service_form, "name": "Beta Service", "slug": "beta", "domain": "beta.example.com",
    })
    response = await admin.get("/", params={"q": query})
    assert response.status_code == 200
    actual = {slug for slug in ("alpha", "beta") if f'href="/services/{slug}"' in response.text}
    assert actual == expected
