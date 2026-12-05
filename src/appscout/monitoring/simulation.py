"""Local demo status overrides with incidents in the shared service history."""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select, text

from appscout.db.incident import Incident
from appscout.db.metadata import metadata as metadata
from appscout.db.service import Service
from appscout.monitoring.catalog_policy import is_retired


async def active_overrides(db, service_ids):
    rows = await db.execute(text(
        "SELECT service_id, status, token FROM simulation_overrides "
        "WHERE service_id = ANY(CAST(:ids AS uuid[])) AND expires_at > statement_timestamp()"
    ), {"ids": service_ids})
    return {row.service_id: row for row in rows}


async def change_simulation(db, settings, slug, status=None, ttl=120):
    if not settings.simulation_allowed:
        raise ValueError("Simulation requires local deployment and DEMO_SIMULATION_ENABLED=true")
    if status is not None and (status not in {"down", "degraded"} or not 1 <= ttl <= 3600):
        raise ValueError("Use down/degraded with TTL 1..3600 seconds")

    service = await db.scalar(select(Service).where(Service.slug == slug).with_for_update())
    if service is None or is_retired(service.domain):
        raise ValueError("Active service slug does not exist")

    # Never alter genuine detector or official incidents. 'manual' is an internal
    # marker, and does not affect the appearance of the shared history page.
    await db.execute(text(
        "UPDATE incidents SET resolved_at = statement_timestamp() "
        "WHERE service_id = :id AND source = 'detector' AND vendor_status = 'manual' "
        "AND (resolved_at IS NULL OR resolved_at > statement_timestamp())"
    ), {"id": service.id})
    await db.execute(text(
        "DELETE FROM simulation_overrides WHERE expires_at <= statement_timestamp()"
    ))

    if status is None:
        await db.execute(text(
            "DELETE FROM simulation_overrides WHERE service_id = :id"
        ), {"id": service.id})
    else:
        result = await db.execute(text(
            "INSERT INTO simulation_overrides (service_id, status, token, expires_at) "
            "VALUES (:id, :status, :token, statement_timestamp() + CAST(:ttl AS interval)) "
            "ON CONFLICT (service_id) DO UPDATE SET status = excluded.status, "
            "token = excluded.token, expires_at = excluded.expires_at "
            "RETURNING expires_at"
        ), {"id": service.id, "status": status, "token": uuid4(),
            "ttl": timedelta(seconds=ttl)})
        expires_at = result.scalar_one()
        # Schedule the history record's end at the same instant as the override.
        # This needs no extra worker; the history query treats a future end as active.
        db.add(Incident(
            service_id=service.id, source="detector", status=status,
            title="Service outage" if status == "down" else "Service degradation",
            vendor_status="manual", opened_at=expires_at - timedelta(seconds=ttl),
            resolved_at=expires_at,
        ))

    await db.commit()
    return service.slug
