"""Read-time evidence validation shared by HTML and internal polling."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from appscout.db.check import Check
from appscout.db.check_attempt import CheckAttempt
from appscout.db.service import Service
from appscout.monitoring.catalog_policy import is_retired
from appscout.monitoring.runner import fingerprint
from appscout.monitoring.sources import POLICY, source_for


async def global_statuses(session, slugs):
    if not slugs:
        return {}
    latest_id = select(CheckAttempt.id).where(CheckAttempt.check_id == Check.id).order_by(
        CheckAttempt.slot_at.desc(),
    ).limit(1).correlate(Check).scalar_subquery()
    rows = await session.execute(
        select(Service.slug, Service.domain, Check, CheckAttempt).select_from(Service)
        .join(Check, Check.service_id == Service.id)
        .outerjoin(CheckAttempt, CheckAttempt.id == latest_id)
        .where(Service.slug.in_(slugs), Check.enabled, Check.purpose == "primary")
    )
    now = datetime.now(UTC)
    values = {}
    for slug, domain, check, attempt in rows:
        if is_retired(domain):
            continue
        source = source_for(check.url)
        status, reason = "unknown", "Global status source unavailable"
        if source and attempt:
            valid = (attempt.detail.get("policy") == POLICY
                     and attempt.detail.get("configuration") == fingerprint(check)
                     and attempt.detail.get("source_url") == source.url)
            fresh = timedelta(0) <= now - attempt.finished_at <= timedelta(
                seconds=2 * check.interval_seconds,
            )
            if valid and fresh and attempt.vendor_indicator is not None:
                status = {"none": "up", "minor": "degraded", "critical": "down"}.get(
                    attempt.vendor_indicator, "unknown",
                )
                reason = "Official service-wide status"
            else:
                reason = "Official status source is unavailable or stale"
        values[slug] = {"status": status, "source_url": source.url if source else None,
                        "reason": reason}
    return values
