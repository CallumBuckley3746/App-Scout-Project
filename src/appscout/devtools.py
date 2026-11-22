"""Local-only simulation CLI; no catalog generation or HTTP mutation endpoint."""

import argparse
import asyncio

from appscout.config import Settings
from appscout.db.session import create_engine, create_session_factory
from appscout.monitoring.simulation import change_simulation


async def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    simulate = commands.add_parser("simulate")
    simulate.add_argument("slug")
    simulate.add_argument("status", choices=["down", "degraded"])
    simulate.add_argument("--ttl", type=int, default=120)
    reset = commands.add_parser("reset")
    reset.add_argument("slug")
    args = parser.parse_args()
    settings = Settings()
    if not settings.simulation_allowed:
        parser.error("Simulation disabled: enable both local deployment and demo simulation")
    engine = create_engine(settings.database_url)
    try:
        async with create_session_factory(engine)() as db:
            await change_simulation(db, settings, args.slug,
                                    args.status if args.command == "simulate" else None,
                                    getattr(args, "ttl", 120))
        print(f"{args.slug}: {args.command} applied; real monitoring data unchanged")
    except ValueError as error:
        parser.error(str(error))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
