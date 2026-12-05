import hashlib
from uuid import UUID

import pytest
from sqlalchemy import select, text

from appscout.auth.passwords import verify_password
from appscout.auth.sessions import session_user
from appscout.db.user import User

USER = {"email": "member@example.com", "password": "member-password-123", "username": "Member"}


async def test_registration_hashes_password_and_cannot_assign_admin(client, db):
    response = await client.post("/api/auth/register", json={**USER, "role": "admin"})
    assert response.status_code == 201
    body = response.json()
    assert body["role"] == "user"
    assert body["username"] == "member"
    assert "password" not in response.text
    user = await db.scalar(select(User).where(User.id == UUID(body["id"])))
    assert user.password_hash != USER["password"]
    assert verify_password(USER["password"], user.password_hash)


async def test_login_me_cookie_logout_invalidates_server_session(client, db):
    assert (await client.post("/api/auth/register", json=USER)).status_code == 201
    response = await client.post("/api/auth/login", json=USER)
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "max-age=3600" in cookie
    token = client.cookies["session_id"]
    assert (await session_user(db, token)).id == UUID(response.json()["id"])
    digest, remaining = (await db.execute(text(
        "SELECT token_hash, expires_at - statement_timestamp() FROM user_sessions"
    ))).one()
    assert digest == hashlib.sha256(token.encode()).digest()
    assert 0 < remaining.total_seconds() <= 3600
    assert (await client.get("/api/auth/me")).json()["email"] == USER["email"]
    assert (await client.post("/api/auth/logout")).status_code == 204
    assert await session_user(db, token) is None
    assert "session_id" not in client.cookies
    client.cookies.set("session_id", token)
    assert (await client.get("/api/auth/me")).status_code == 401


@pytest.mark.parametrize("email", ["member@example.com", "absent@example.com"])
async def test_wrong_credentials(client, email):
    await client.post("/api/auth/register", json=USER)
    response = await client.post(
        "/api/auth/login", json={"email": email, "password": "wrong-password"},
    )
    assert response.status_code == 401
    assert "session_id" not in client.cookies


@pytest.mark.parametrize("field,value", [
    ("email", "invalid"), ("password", "short"), ("username", "bad username"),
])
async def test_invalid_registration(client, field, value):
    assert (await client.post("/api/auth/register", json={**USER, field: value})).status_code == 422


@pytest.mark.parametrize("override", [{}, {"email": "other@example.com"}])
async def test_duplicate_email_or_username(client, override):
    await client.post("/api/auth/register", json=USER)
    assert (await client.post("/api/auth/register", json={**USER, **override})).status_code == 409


async def test_missing_or_expired_session(client, db):
    assert (await client.get("/api/auth/me")).status_code == 401
    await client.post("/api/auth/register", json=USER)
    await client.post("/api/auth/login", json=USER)
    await db.execute(text("UPDATE user_sessions SET expires_at = now()"))
    await db.commit()
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_json_login_rotates_session(client, db):
    await client.post("/api/auth/register", json=USER)
    await client.post("/api/auth/login", json=USER)
    previous = client.cookies["session_id"]
    await client.post("/api/auth/login", json=USER)
    assert client.cookies["session_id"] != previous
    assert await session_user(db, previous) is None


@pytest.mark.parametrize("path", ["/admin", "/admin/services/new", "/admin/services/missing"])
async def test_anonymous_admin_get_redirects_to_login(client, path):
    response = await client.get(path)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/login?next=")


@pytest.mark.parametrize("role,status", [("user", 403), ("admin", 303), ("anonymous", 303)])
async def test_admin_create_role_guard(client, service_form, db, role, status):
    if role != "anonymous":
        credentials = USER if role == "user" else {
            "email": "admin@test.example.com", "password": "test-admin-password-123",
        }
        if role == "user":
            await client.post("/api/auth/register", json=USER)
        await client.post("/api/auth/login", json=credentials)
        assert (await client.get("/admin")).status_code == (200 if role == "admin" else 403)
    response = await client.post("/admin/services/new", data=service_form)
    assert response.status_code == status
    from appscout.db.service import Service

    stored_service = await db.scalar(select(Service))
    assert (stored_service is not None) == (role == "admin")
    if role == "anonymous":
        assert response.headers["location"].startswith("/login?")


async def test_html_auth_flow_and_safe_next(client):
    assert (await client.get("/register")).status_code == 200
    response = await client.post("/register", data=USER)
    assert response.status_code == 303 and response.headers["location"] == "/login?created=1"
    response = await client.post("/login", data={**USER, "next": "https://attacker.example"})
    assert response.status_code == 303 and response.headers["location"] == "/"
    assert (await client.get("/api/auth/me")).status_code == 200
    assert (await client.post("/logout")).status_code == 303
    assert (await client.get("/api/auth/me")).status_code == 401


@pytest.mark.parametrize("role,status", [("anonymous", 303), ("user", 403)])
async def test_all_admin_mutations_are_guarded(admin, service_form, check_form, db, role, status):
    from appscout.db.check import Check
    from appscout.db.service import Service

    await admin.post("/admin/services/new", data=service_form)
    await admin.post("/admin/services/alpha/checks", data=check_form)
    check_id = await db.scalar(select(Check.id))
    await admin.post("/api/auth/logout")
    if role == "user":
        await admin.post("/api/auth/register", json=USER)
        await admin.post("/api/auth/login", json=USER)
    for path, data in [
        ("/admin/services/alpha", {**service_form, "name": "Unauthorized"}),
        ("/admin/services/alpha/delete", {}),
        ("/admin/services/alpha/checks", check_form),
        (f"/admin/services/alpha/checks/{check_id}", {**check_form, "interval_seconds": "120"}),
        (f"/admin/services/alpha/checks/{check_id}/delete", {}),
    ]:
        assert (await admin.post(path, data=data)).status_code == status
    await db.rollback()
    assert (await db.scalar(select(Service))).name == service_form["name"]
    assert (await db.scalar(select(Check))).interval_seconds == 60

async def test_sessions_are_independent_and_cascade_on_user_deletion(client, db):
    await client.post("/api/auth/register", json=USER)
    await client.post("/api/auth/login", json=USER)
    first = client.cookies["session_id"]
    client.cookies.clear()
    await client.post("/login", data=USER)
    second = client.cookies["session_id"]
    assert first != second
    await client.post("/logout")
    assert await session_user(db, second) is None
    assert (await session_user(db, first)).email == USER["email"]
    await db.execute(text("DELETE FROM users WHERE email = :email"), {"email": USER["email"]})
    await db.commit()
    assert await db.scalar(text("SELECT count(*) FROM user_sessions")) == 0
