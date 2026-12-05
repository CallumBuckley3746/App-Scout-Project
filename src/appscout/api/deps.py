from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Cookie, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from appscout.auth.sessions import COOKIE_NAME, session_user
from appscout.config import Settings
from appscout.db.user import User


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    session_factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    async with session_factory() as session:
        try:
            yield session
        finally:
            if session.in_transaction():
                await session.rollback()


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


DbSession = Annotated[AsyncSession, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]
SessionCookie = Annotated[str | None, Cookie(alias=COOKIE_NAME)]


async def get_current_user(
    session: DbSession,
    session_id: SessionCookie = None,
) -> User:
    user = await session_user(session, session_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


@dataclass(frozen=True)
class Viewer:
    id: UUID
    email: str
    role: str


async def get_viewer(
    session: DbSession,
    session_id: SessionCookie = None,
) -> Viewer | None:
    user = await session_user(session, session_id)
    if user is None:
        return None
    return Viewer(id=user.id, email=user.email, role=user.role)


CurrentViewer = Annotated[Viewer | None, Depends(get_viewer)]
