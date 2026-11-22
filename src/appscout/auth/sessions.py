import hashlib
import secrets
from datetime import timedelta
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from appscout.db.user import User

COOKIE_NAME = "session_id"


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


async def create_session(
    db: AsyncSession, user_id: UUID, ttl_seconds: int, previous_token: str | None = None,
) -> str:
    token = secrets.token_urlsafe(32)
    await db.execute(text(
        "DELETE FROM user_sessions WHERE expires_at <= statement_timestamp() OR token_hash = :old"
    ), {"old": _digest(previous_token) if previous_token else None})
    await db.execute(text(
        "INSERT INTO user_sessions (token_hash, user_id, expires_at) "
        "VALUES (:digest, :user, statement_timestamp() + CAST(:ttl AS interval))"
    ), {"digest": _digest(token), "user": user_id, "ttl": timedelta(seconds=ttl_seconds)})
    await db.commit()
    return token


async def session_user(db: AsyncSession, token: str | None) -> User | None:
    if not token:
        return None
    statement = select(User).from_statement(text(
        "SELECT u.* FROM users u JOIN user_sessions s ON s.user_id = u.id "
        "WHERE s.token_hash = :digest AND s.expires_at > statement_timestamp()"
    ))
    return await db.scalar(statement, {"digest": _digest(token)})


async def delete_session(db: AsyncSession, token: str) -> None:
    await db.execute(text("DELETE FROM user_sessions WHERE token_hash = :digest"),
                     {"digest": _digest(token)})
    await db.commit()
