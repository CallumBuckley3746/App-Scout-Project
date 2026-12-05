"""Explicitly retired catalog domains; keep stored history without cascading deletion."""

RETIRED_DOMAINS = frozenset({"youtube.com", "whatsapp.com", "spotify.com"})
# The legacy duplicate uses the apex domain; the retained record uses www.
RETIRED_EXACT_DOMAINS = frozenset({"cloudflare.com"})


def is_retired(domain):
    name = domain.casefold().rstrip(".")
    return name in RETIRED_EXACT_DOMAINS or any(
        name == root or name.endswith("." + root) for root in RETIRED_DOMAINS
    )
