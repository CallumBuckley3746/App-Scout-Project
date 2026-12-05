import pytest
from markupsafe import escape

from appscout.db.service import Service


@pytest.fixture
async def searchable_catalog(db):
    prefix = ("a" * 50 + ".") * 2
    domains = [prefix + "one.example", prefix + "two.example"]
    for slug, name, domain in zip(
        ("first", "second"), (r"Clock_100%\Monitor", "Second service"), domains, strict=True,
    ):
        db.add(Service(name=name, slug=slug, domain=domain, homepage_url=f"https://{domain}"))
    await db.commit()
    return domains


@pytest.mark.parametrize("query,expected", [
    ("", {"first", "second"}), ("   ", {"first", "second"}),
    ("100%\\", {"first"}), (r"%\Monitor", {"first"}), ("Clock_100", {"first"}),
    (r"\%", set()), (r"\_", set()), (r"\\", set()), ("%_", set()),
    ("Clock%Monitor", set()), ("Clock_101", set()),
    ("  cLoCk  ", {"first"}), ("%", {"first"}), ("_", {"first"}),
    ("\\", {"first"}), ("absent", set()), ("a" * 254, set()), ('<b>"absent"</b>', set()),
])
async def test_guest_search(client, searchable_catalog, query, expected):
    response = await client.get("/", params={"q": query})
    assert response.status_code == 200
    html = response.text
    assert f'value="{escape(query.strip())}"' in html
    assert {s for s in ("first", "second") if f'href="/services/{s}"' in html} == expected
    if expected:
        assert f'class="unknown"><b>{len(expected)}</b>' in html
    elif query.strip():
        assert f"Nothing matched “{escape(query.strip())}”." in html


async def test_guest_search_distinguishes_long_domains(client, searchable_catalog):
    query = searchable_catalog[0]
    response = await client.get("/", params={"q": query})
    assert response.status_code == 200
    assert 'href="/services/first"' in response.text
    assert 'href="/services/second"' not in response.text
    assert f'value="{query}"' in response.text
