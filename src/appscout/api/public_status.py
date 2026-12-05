from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from appscout.api.deps import DbSession
from appscout.api.schemas import PublicService
from appscout.catalog.public_feed import public_services

router = APIRouter(prefix="/api/public/services", tags=["Public service status"])


@router.get("", response_model=list[PublicService])
async def list_public_services(
    session: DbSession,
    q: Annotated[str, Query(description="Literal substring of the name or domain.")] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
):
    """List visible services in slug order, with their latest evidence-validated status."""
    return await public_services(session, query=q.strip(), limit=limit, offset=offset)


@router.get("/{slug}", response_model=PublicService, responses={404: {"description": "Not found"}})
async def get_public_service(slug: str, session: DbSession):
    """Read the current public status of one service."""
    rows = await public_services(session, slug=slug.strip().casefold(), limit=1)
    if not rows:
        raise HTTPException(404, "Service not found")
    return rows[0]
