"""Single process collecting official service-wide status; no generated catalog data."""

import argparse
import asyncio
import hashlib
import http.client
import json
import logging
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text

from appscout.config import Settings
from appscout.db.check import Check
from appscout.db.check_attempt import CheckAttempt
from appscout.db.check_state import CheckState
from appscout.db.incident import Incident
from appscout.db.metadata import metadata as metadata
from appscout.db.service import Service
from appscout.db.service_card import ServiceCard
from appscout.db.session import create_engine, create_session_factory
from appscout.monitoring.catalog_policy import is_retired
from appscout.monitoring.results import Observation, Thresholds
from appscout.monitoring.sources import (
    POLICY,
    parse_incidents,
    parse_summary,
    request_https,
    source_for,
)
from appscout.monitoring.state_machine import State, transition

LOG = logging.getLogger(__name__)


def fingerprint(check):
    values = [POLICY, *[getattr(check, field) for field in (
        "kind", "purpose", "url", "enabled", "interval_seconds", "timeout_ms",
        "slow_threshold_ms", "failure_threshold", "recovery_threshold",
    )]]
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


async def probe(check, slot, request=request_https):
    started, clock = datetime.now(UTC), time.monotonic()
    code, error, vendor, raw_indicator = None, None, None, None
    context = {}
    source = source_for(check.url)
    if source is None:
        error = "global_source_unavailable"
    else:
        try:
            code, body = await asyncio.wait_for(
                asyncio.to_thread(request, source.url, check.timeout_ms / 1000),
                timeout=check.timeout_ms / 1000,
            )
            if code == 200:
                vendor, raw_indicator = parse_summary(body, source)
                if source.incidents_url:
                    try:
                        remaining = check.timeout_ms / 1000 - (time.monotonic() - clock)
                        if remaining <= 0:
                            raise TimeoutError("incident_context_deadline")
                        context_code, context_body = await asyncio.wait_for(
                            asyncio.to_thread(request, source.incidents_url, remaining),
                            timeout=remaining,
                        )
                        if context_code != 200:
                            raise ValueError("incident_context_http_error")
                        context["official_incidents"] = parse_incidents(context_body, source)
                    except (OSError, ValueError, TypeError, UnicodeError,
                            RecursionError, http.client.HTTPException):
                        context["incidents_error"] = "incident_context_unavailable"
            else:
                error = "status_source_http_error"
        except ssl.SSLError:
            error = "status_source_tls_error"
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
            error = "status_source_invalid_response"
        except http.client.HTTPException:
            error = "status_source_invalid_http"
        except (TimeoutError, OSError):
            error = "status_source_unreachable"
    result = {"none": "success", "minor": "slow", "critical": "failure"}.get(vendor, "unknown")
    return Observation(
        check_id=check.id, config_revision=1, kind="status_page", slot_at=slot,
        started_at=started, finished_at=datetime.now(UTC), result=result,
        vendor_indicator=vendor, http_status=code,
        latency_ms=int((time.monotonic() - clock) * 1000), error_code=error,
        detail={"policy": POLICY, "source_url": source.url if source else None,
                "provider_indicator": raw_indicator, **context},
    )


async def apply(factory, original, observation):
    source = source_for(original.url)
    if (observation.check_id != original.id or observation.kind != "status_page"
            or observation.detail.get("policy") != POLICY
            or observation.detail.get("source_url") != (source.url if source else None)
            or (source is None and observation.vendor_indicator is not None)):
        raise ValueError("Only matching official global observations may update cards")
    async with factory() as db, db.begin():
        service = await db.scalar(select(Service).where(
            Service.id == original.service_id,
        ).with_for_update())
        check = await db.scalar(select(Check).where(Check.id == original.id).with_for_update())
        if service is None or check is None or not check.enabled:
            return False
        if is_retired(service.domain):
            return False
        if fingerprint(check) != fingerprint(original):
            return False
        prior = await db.scalar(select(CheckAttempt).where(
            CheckAttempt.check_id == check.id,
        ).order_by(CheckAttempt.slot_at.desc()).limit(1))
        if prior and prior.slot_at >= observation.slot_at:
            return False
        current = State()
        if prior and prior.detail.get("configuration") == fingerprint(check):
            current = State.model_validate(prior.detail.get("confirmed_state", {}))
        state = transition(current, observation, Thresholds(
            failure_threshold=check.failure_threshold, recovery_threshold=check.recovery_threshold,
            interval_seconds=check.interval_seconds,
        )).state
        attempt = CheckAttempt(
            check_id=check.id, slot_at=observation.slot_at, result=observation.result,
            http_status=observation.http_status, latency_ms=observation.latency_ms,
            vendor_indicator=observation.vendor_indicator,
            error=observation.error_code, started_at=observation.started_at,
            finished_at=observation.finished_at,
            detail={**observation.detail, "configuration": fingerprint(check),
                    "confirmed_state": state.model_dump(mode="json")},
        )
        db.add(attempt)
        saved = await db.get(CheckState, check.id)
        if saved is None:
            saved = CheckState(check_id=check.id)
            db.add(saved)
        fields = ("consecutive_failures", "consecutive_successes", "last_result", "last_slot_at")
        for field in fields:
            setattr(saved, field, getattr(state, field))
        saved.updated_at = observation.finished_at
        check.next_run_at = observation.slot_at + timedelta(seconds=check.interval_seconds)
        await db.flush()
        # Extra checks and local measurements cannot override global status.
        if check.purpose != "primary":
            return True
        card = await db.get(ServiceCard, service.id)
        if card is None:
            card = ServiceCard(service_id=service.id, status="unknown")
            db.add(card)
        opened = await db.scalar(select(Incident).where(
            Incident.service_id == service.id, Incident.source == "status_page",
            Incident.external_id.like("global:%"), Incident.resolved_at.is_(None),
        ).order_by(Incident.opened_at.desc()).limit(1))
        if state.status in {"down", "degraded"}:
            title = "Official service-wide status reports an outage" if state.status == "down" \
                else "Official status reports partial disruption"
            if opened is None:
                db.add(Incident(
                    service_id=service.id, source="status_page", status=state.status,
                    external_id=f"global:{check.id}:{attempt.id}", title=title,
                    vendor_status=observation.detail["provider_indicator"],
                    opened_at=observation.finished_at, opened_by_attempt_id=attempt.id,
                ))
            else:
                opened.status = state.status
                opened.title = title
                opened.vendor_status = observation.detail["provider_indicator"]
        elif state.status == "up" and opened is not None:
            opened.resolved_at = observation.finished_at
            opened.resolved_by_attempt_id = attempt.id
        if card.status != state.status:
            card.status_since = observation.finished_at
        card.status = state.status
        card.last_checked_at = card.updated_at = observation.finished_at
        return True


async def run(factory, once=False, probe_fn=probe):
    async with factory() as lock:
        if not await lock.scalar(text("SELECT pg_try_advisory_lock(731003)")):
            raise RuntimeError("A monitor is already running")
        await lock.commit()
        first_pass = True
        try:
            while True:
                await lock.execute(text("SELECT 1"))
                await lock.commit()
                now = datetime.now(UTC)
                async with factory() as db:
                    statement = select(Check, Service.domain).join(Service).where(
                        Check.enabled, Check.kind.in_(("http", "status_page")),
                        Check.purpose != "breach",
                    )
                    if not first_pass:
                        statement = statement.where(Check.next_run_at <= now)
                    checks = [check for check, domain in (await db.execute(statement)).all()
                              if not is_retired(domain)]
                for check in checks:
                    try:
                        result = await probe_fn(check, now)
                        await apply(factory, check, result)
                        LOG.info("check=%s result=%s source=%s error=%s", check.id, result.result,
                                 result.detail.get("source_url"), result.error_code)
                    except Exception:
                        LOG.exception("check=%s processing failed", check.id)
                first_pass = False
                if once:
                    return
                await asyncio.sleep(2)
        finally:
            await lock.execute(text("SELECT pg_advisory_unlock(731003)"))
            await lock.commit()


async def main():
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=2))
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    settings = Settings()
    engine = create_engine(settings.database_url)
    try:
        await run(create_session_factory(engine), args.once)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
