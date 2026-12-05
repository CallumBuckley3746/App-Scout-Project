"""The shared page shell and API documentation use the project name."""


def assert_brand(response):
    assert response.status_code == 200
    assert 'class="brand" href="/">AppScout</a>' in response.text
    assert " — AppScout</title>" in response.text


async def test_guest_pages_and_api_title(client):
    for path in ("/", "/login", "/register"):
        assert_brand(await client.get(path))
    response = await client.get("/openapi.json")
    assert response.status_code == 200
    assert response.json()["info"]["title"] == "AppScout"


async def test_catalog_detail_history_and_admin_brand(admin, service_form):
    response = await admin.post("/admin/services/new", data=service_form)
    assert response.status_code == 303
    for path in (
        "/", "/services/alpha", "/services/alpha/incidents",
        "/admin", "/admin/services/new", "/admin/services/alpha",
    ):
        assert_brand(await admin.get(path))
