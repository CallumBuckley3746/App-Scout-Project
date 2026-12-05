from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from appscout.db.incident import Incident
from appscout.db.service import Service
from appscout.monitoring.catalog_policy import is_retired

PAGE_SIZE = 20
HistoryFilter = Literal["all", "active", "resolved"]


@dataclass(frozen=True)
class IncidentRow:
    title: str
    status: str
    source: str
    opened_at: datetime
    resolved_at: datetime | None


async def visible_service(session: AsyncSession, slug: str) -> Service | None:
    service = await session.scalar(select(Service).where(Service.slug == slug))
    if service is None or is_retired(service.domain):
        return None
    return service


async def incident_rows(
    session: AsyncSession, service_id: UUID, *, limit: int, offset: int = 0,
    state: HistoryFilter = "all", official_only: bool = False,
) -> tuple[IncidentRow, ...]:
    # Demo incidents keep a scheduled end timestamp. Until it is reached they
    # appear active. All other incidents retain the existing history semantics.
    future_manual = and_(
        Incident.source == "detector", Incident.vendor_status == "manual",
        Incident.resolved_at > func.statement_timestamp(),
    )
    visible_end = case((future_manual, None), else_=Incident.resolved_at).label("resolved_at")
    statement = select(
        Incident.title, Incident.status, Incident.source, Incident.opened_at, visible_end,
    ).where(Incident.service_id == service_id)
    if state == "active":
        statement = statement.where(or_(Incident.resolved_at.is_(None), future_manual))
    elif state == "resolved":
        statement = statement.where(and_(
            Incident.resolved_at.is_not(None),
            or_(Incident.vendor_status.is_distinct_from("manual"),
                Incident.source != "detector",
                Incident.resolved_at <= func.statement_timestamp()),
        ))
    if official_only:
        statement = statement.where(Incident.source == "status_page")
    statement = statement.order_by(Incident.opened_at.desc(), Incident.id.desc())
    result = await session.execute(statement.limit(limit).offset(offset))
    return tuple(IncidentRow(**row) for row in result.mappings())
