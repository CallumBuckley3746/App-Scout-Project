"""Internal visible-card refresh; separate from the reserved public status API."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from appscout.api.deps import AppSettings, DbSession
from appscout.monitoring.catalog_policy import is_retired
from appscout.monitoring.read import global_statuses
from appscout.monitoring.simulation import active_overrides

router = APIRouter(prefix="/monitoring", include_in_schema=False)


@router.get("/snapshot")
async def snapshot(
    response: Response, db: DbSession, settings: AppSettings,
    slug: Annotated[list[str] | None, Query(max_length=200)] = None,
):
    response.headers["Cache-Control"] = "no-store"
    slugs = list(dict.fromkeys(slug or []))
    if any(len(item) > 64 for item in slugs):
        raise HTTPException(422, "Invalid slug")
    if not slugs:
        return {"services": []}
    rows = (await db.execute(text(
        "SELECT service_id,slug,name,domain,status,status_since,last_checked_at "
        "FROM service_overview WHERE slug = ANY(CAST(:slugs AS text[]))"
    ), {"slugs": slugs})).mappings().all()
    rows = [row for row in rows if not is_retired(row["domain"])]
    states = await global_statuses(db, slugs)
    overlays = {}
    if settings.simulation_allowed and rows:
        try:
            overlays = await active_overrides(db, [row["service_id"] for row in rows])
        except SQLAlchemyError as error:
            raise HTTPException(503, "Simulation state temporarily unavailable") from error
    services = []
    for row in rows:
        overlay = overlays.get(row["service_id"])
        state = states.get(row["slug"], {"status": "unknown", "source_url": None,
                                         "reason": "Global status source unavailable"})
        services.append({
            "slug": row["slug"], "name": row["name"], "real_status": state["status"],
            "status": overlay.status if overlay else state["status"],
            "source_url": state["source_url"],
            "reason": f"Local demonstration override. Official status: {state['status']}"
            if overlay else state["reason"],
            "simulation": overlay is not None,
            "simulation_token": str(overlay.token) if overlay else None,
            "status_since": row["status_since"] if state["status"] == row["status"] else None,
            "last_checked_at": row["last_checked_at"],
        })
    return {"services": services}
