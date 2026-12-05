"""Manual external-network acceptance, never collected by pytest.

Run only via test Compose + compose.live.yml. Creates only test catalog rows.
The second subprocess proves the runner resumes persisted work after process exit.
"""

import asyncio
import subprocess
import sys
from datetime import UTC, datetime, timedelta

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from appscout.catalog.read import list_services
from appscout.config import Settings
from appscout.db.check import Check
from appscout.db.check_attempt import CheckAttempt
from appscout.db.session import create_engine, create_session_factory
from appscout.main import create_app
from tests.monitoring_data import TARGETS, add_targets
from tests.safety import DATABASE_URL, validate_environment, verify_target


async def main():
    validate_environment()
    await verify_target(DATABASE_URL)
    engine = create_engine(DATABASE_URL)
    factory = create_session_factory(engine)
    try:
        await add_targets(factory)
        async with factory() as db:
            initial_count = len((await db.scalars(select(CheckAttempt))).all())
        for iteration in range(2):
            await verify_target(DATABASE_URL)
            async with factory() as db, db.begin():
                await db.execute(update(Check).values(
                    next_run_at=datetime.now(UTC) - timedelta(seconds=1),
                ))
            await asyncio.to_thread(subprocess.run, [
                sys.executable, "-m", "appscout.monitoring.runner", "--once",
            ], check=True, timeout=120)
            async with factory() as db:
                attempts = (await db.scalars(select(CheckAttempt))).all()
                rows = await list_services(db, "")
                print("process", iteration + 1, "attempts", len(attempts), flush=True)
                for row in rows:
                    print(row.slug, row.status, row.last_checked_at, flush=True)
                confirmed = [row for row in rows if row.status in {"up", "degraded"}]
                assert confirmed, "No successful target; inspect HTTP results/network"
                assert len(attempts) == initial_count + len(TARGETS) * (iteration + 1)
        settings = Settings(
            _env_file=None, database_url=DATABASE_URL,
            admin_email="admin@test.example.com", admin_password="test-admin-password-123",
        )
        app = create_app(settings)
        async with app.router.lifespan_context(app), AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver",
        ) as client:
            response = await client.get(f"/services/{confirmed[0].slug}")
            assert response.status_code == 200 and confirmed[0].status.title() in response.text
            print("HTML card route", confirmed[0].slug, response.status_code, flush=True)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
