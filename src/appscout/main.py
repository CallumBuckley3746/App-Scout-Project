from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles

from appscout.api.admin_pages import router as admin_router
from appscout.api.auth import router as auth_router
from appscout.api.errors import request_validation_exception_handler
from appscout.api.history_pages import router as history_router
from appscout.api.monitoring import router as monitoring_router
from appscout.api.public_status import router as public_status_router
from appscout.api.site import router as site_router
from appscout.auth.accounts import ensure_admin
from appscout.config import Settings
from appscout.db.session import create_engine, create_session_factory


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(resolved.database_url)
        session_factory = create_session_factory(engine)
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.settings = resolved
        async with session_factory() as session:
            await ensure_admin(session, resolved.admin_email, resolved.admin_password)
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(title="AppScout", debug=False, redirect_slashes=False, lifespan=lifespan)
    app.state.settings = resolved
    app.add_exception_handler(RequestValidationError, request_validation_exception_handler)
    app.include_router(auth_router)
    app.include_router(site_router)
    app.include_router(history_router)
    app.include_router(admin_router)
    app.include_router(monitoring_router)
    app.include_router(public_status_router)
    app.mount(
        "/static",
        StaticFiles(directory=Path(__file__).resolve().parent / "static"),
        name="static",
    )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
