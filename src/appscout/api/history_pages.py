from typing import Annotated

from fastapi import APIRouter, Query, Request

from appscout.api.deps import CurrentViewer, DbSession
from appscout.api.render import page as render_page
from appscout.catalog.incident_history import (
    PAGE_SIZE,
    HistoryFilter,
    incident_rows,
    visible_service,
)

router = APIRouter(include_in_schema=False)


@router.get("/services/{slug}/incidents")
async def incident_history(
    request: Request, slug: str, session: DbSession, viewer: CurrentViewer,
    state: HistoryFilter = "all", page: Annotated[int, Query(ge=1)] = 1,
):
    service = await visible_service(session, slug.strip().casefold())
    offset = (page - 1) * PAGE_SIZE
    if service is None or offset > 2**63 - 1:
        return render_page(request, "missing.html", status_code=404, viewer=viewer)
    rows = await incident_rows(session, service.id, limit=PAGE_SIZE + 1, offset=offset, state=state)
    if page > 1 and not rows:
        return render_page(request, "missing.html", status_code=404, viewer=viewer)
    return render_page(
        request, "incident_history.html", viewer=viewer, service=service, state=state,
        incidents=rows[:PAGE_SIZE], number=page, has_next=len(rows) > PAGE_SIZE,
    )
