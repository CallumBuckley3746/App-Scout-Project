"""Test-only catalog fixtures; never imported by application code."""

import json

from appscout.db.check import Check
from appscout.db.service import Service
from appscout.monitoring.sources import CLOUDFLARE, DISCORD, GITHUB, REDDIT

TARGETS = {
    "github": ("GitHub", "github.com", GITHUB.url),
    "discord": ("Discord", "discord.com", DISCORD.url),
    "cloudflare": ("Cloudflare", "www.cloudflare.com", CLOUDFLARE.url),
    "reddit": ("Reddit", "www.reddit.com", REDDIT.url),
}


async def add_targets(factory):
    async with factory() as db, db.begin():
        for slug, (name, domain, url) in TARGETS.items():
            service = Service(slug=slug, name=name, domain=domain, homepage_url=f"https://{domain}/")
            db.add(service)
            await db.flush()
            db.add(Check(service_id=service.id, kind="status_page", purpose="primary", url=url))


def summary(indicator="none", source=GITHUB):
    return 200, json.dumps({
        "page": {"id": source.page_id}, "status": {"indicator": indicator},
    }).encode()
