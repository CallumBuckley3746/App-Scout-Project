"""Verified official overall-status feeds, never local reachability probes."""

import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

POLICY = "official-global-v1"
MAX_BYTES = 1_000_000


@dataclass(frozen=True)
class Source:
    url: str
    page_id: str
    incidents_url: str | None = None


GITHUB = Source("https://www.githubstatus.com/api/v2/summary.json", "kctbh9vrtdwd")
DISCORD = Source("https://discordstatus.com/api/v2/summary.json", "srhpyqt94yxb")
CLOUDFLARE = Source("https://www.cloudflarestatus.com/api/v2/summary.json", "yh6f0r4529hb")
REDDIT = Source("https://www.redditstatus.com/api/v2/status.json", "2kbc0d48tv3j",
                "https://www.redditstatus.com/api/v2/incidents.json")
NOTION = Source("https://www.notion-status.com/api/v2/status.json", "01KK2QB40MG2D5J5K7B7PVS0A6")
SOURCES = {source.url: source for source in (GITHUB, DISCORD, CLOUDFLARE, REDDIT, NOTION)}
FETCH_URLS = frozenset(SOURCES) | {REDDIT.incidents_url}
# Existing catalog checks continue to work without changing stored URLs or creating rows.
ALIASES = {
    "https://github.com": GITHUB,
    "https://github.com/": GITHUB,
    "https://discord.com": DISCORD,
    "https://discord.com/": DISCORD,
    "https://www.cloudflare.com": CLOUDFLARE,
    "https://www.cloudflare.com/": CLOUDFLARE,
    "https://www.reddit.com/": REDDIT,
    "https://reddit.com/": REDDIT,
    "https://www.notion.so": NOTION,
    "https://www.notion.so/": NOTION,
}


def source_for(url):
    return SOURCES.get(url) or ALIASES.get(url)


def request_https(url, timeout):
    """Bounded JSON fetch: exact allowlist, public DNS pinning, verified TLS, no redirects."""
    if url not in FETCH_URLS:
        raise ValueError("target_not_allowed")
    deadline = time.monotonic() + timeout
    host, path = urlsplit(url).hostname, urlsplit(url).path
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    ips = [item[4][0] for item in addresses]
    if not ips or any(not ipaddress.ip_address(ip).is_global for ip in ips):
        raise ValueError("non_public_dns")
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("dns_deadline")
    connection = http.client.HTTPSConnection(
        host, timeout=remaining, context=ssl.create_default_context(),
    )
    connection._create_connection = lambda address, timeout, source_address=None: (
        socket.create_connection((ips[0], 443), timeout=timeout)
    )
    try:
        connection.connect()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("tls_deadline")
        connection.sock.settimeout(remaining)
        connection.request("GET", path, headers={
            "User-Agent": "AppScout/1.0", "Accept": "application/json",
        })
        transport = connection.sock
        response = connection.getresponse()
        if response.status != 200:
            return response.status, b""
        if response.getheader("Content-Type", "").split(";")[0] != "application/json":
            raise ValueError("invalid_content_type")
        # Reapply the total deadline between chunks, including a slow response body.
        chunks, size = [], 0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("body_deadline")
            transport.settimeout(remaining)
            chunk = response.read1(min(65536, MAX_BYTES + 1 - size))
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
            if size > MAX_BYTES:
                raise ValueError("response_too_large")
        return response.status, b"".join(chunks)
    finally:
        connection.close()


def parse_summary(raw, source):
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ValueError("invalid_body")
    payload = json.loads(raw)
    if not isinstance(payload, dict) or not isinstance(payload.get("page"), dict):
        raise ValueError("invalid_page")
    if payload["page"].get("id") != source.page_id:
        raise ValueError("unexpected_page")
    status = payload.get("status")
    if not isinstance(status, dict):
        raise ValueError("invalid_status")
    # Statuspage's major indicator denotes a partial outage, not a global total outage.
    mapping = {"none": "none", "minor": "minor", "major": "minor", "critical": "critical"}
    indicator = status.get("indicator")
    if not isinstance(indicator, str) or indicator not in mapping:
        raise ValueError("invalid_indicator")
    return mapping[indicator], indicator


def parse_incidents(raw, source):
    """Bound active context only; historical incidents never decide overall status."""
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ValueError("invalid_body")
    payload = json.loads(raw)
    if not isinstance(payload, dict) or not isinstance(payload.get("page"), dict):
        raise ValueError("invalid_page")
    if (payload["page"].get("id") != source.page_id
            or not isinstance(payload.get("incidents"), list)):
        raise ValueError("invalid_incidents")
    active = []
    for item in payload["incidents"]:
        if not isinstance(item, dict):
            raise ValueError("invalid_incident")
        if item.get("status") in {"resolved", "postmortem"} or item.get("resolved_at"):
            continue
        if item.get("status") not in {"investigating", "identified", "monitoring"}:
            raise ValueError("invalid_incident_status")
        if not all(isinstance(item.get(key), str) for key in ("id", "name", "impact")):
            raise ValueError("invalid_incident_fields")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", item["id"]):
            raise ValueError("invalid_incident_id")
        if item["impact"] not in {"none", "minor", "major", "critical"}:
            raise ValueError("invalid_incident_impact")
        active.append({"id": item["id"], "name": item["name"][:160],
                       "status": item["status"], "impact": item["impact"]})
        if len(active) == 3:
            break
    return active
