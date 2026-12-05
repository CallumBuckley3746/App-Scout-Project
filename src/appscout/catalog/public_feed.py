from sqlalchemy import column, or_, select, table
from sqlalchemy.ext.asyncio import AsyncSession

from appscout.catalog.read import search_pattern
from appscout.monitoring.catalog_policy import RETIRED_DOMAINS, RETIRED_EXACT_DOMAINS
from appscout.monitoring.read import global_statuses

overview = table(
    "service_overview", column("slug"), column("name"), column("domain"), column("status"),
    column("status_since"), column("last_checked_at"),
)


async def public_services(
    session: AsyncSession, *, query: str = "", slug: str | None = None, limit: int = 20,
    offset: int = 0,
) -> list[dict]:
    if len(query) > 253 or "\x00" in query:
        return []
    fields = overview.c
    # Stored domains are normalized by the catalog and constrained by PostgreSQL.
    statement = select(overview).where(
        fields.domain.not_in(RETIRED_DOMAINS | RETIRED_EXACT_DOMAINS),
        *(~fields.domain.endswith("." + root) for root in sorted(RETIRED_DOMAINS)),
    )
    if slug is not None:
        if "\x00" in slug or len(slug) > 64:
            return []
        statement = statement.where(fields.slug == slug)
    if query:
        pattern = search_pattern(query)
        statement = statement.where(or_(
            fields.name.ilike(pattern, escape="\\"), fields.domain.ilike(pattern, escape="\\"),
        ))
    result = await session.execute(statement.order_by(fields.slug).limit(limit).offset(offset))
    rows = result.mappings().all()
    states = await global_statuses(session, [row["slug"] for row in rows])
    services = []
    for row in rows:
        status = states.get(row["slug"], {}).get("status", "unknown")
        services.append({
            **row, "status": status,
            "status_since": row["status_since"] if status == row["status"] else None,
        })
    return services
