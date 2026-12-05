"""Aggregate confirmed per-check states, not last raw probe results."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from appscout.monitoring.results import Status


class CheckSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    purpose: Literal["primary", "extra", "breach"]
    status: Status = "unknown"
    checked_at: AwareDatetime | None = None
    interval_seconds: int = Field(default=60, ge=30, le=86400, strict=True)
    enabled: bool = True


def is_stale(check: CheckSnapshot, now: datetime) -> bool:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return check.checked_at is None or not (
        timedelta(0) <= now - check.checked_at <= timedelta(seconds=2 * check.interval_seconds)
    )


@dataclass(frozen=True)
class CardDecision:
    status: Status
    stale: bool
    stale_extra_count: int = 0


def aggregate(checks: Sequence[CheckSnapshot], *, now: datetime) -> CardDecision:
    """Missing primary is unknown; stale primary retains status with a stale flag.

    Breach/disabled checks do not participate. Only fresh unhealthy extras can
    lower an up primary to degraded. Duplicated primaries are a configuration error.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    primaries = [c for c in checks if c.enabled and c.purpose == "primary"]
    if len(primaries) > 1:
        raise ValueError("multiple enabled primary checks")
    extras = [c for c in checks if c.enabled and c.purpose == "extra"]
    stale_count = sum(is_stale(c, now) for c in extras)
    if not primaries:
        return CardDecision("unknown", True, stale_count)
    primary = primaries[0]
    status = primary.status
    if status == "up" and any(
        c.status in {"degraded", "down"} and not is_stale(c, now) for c in extras
    ):
        status = "degraded"
    return CardDecision(status, is_stale(primary, now), stale_count)
