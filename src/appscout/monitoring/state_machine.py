"""Pure per-check transitions; persistence/revision/lease checks belong to the caller."""

from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from appscout.monitoring.results import Observation, Result, Status, Thresholds


class State(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    status: Status = "unknown"
    consecutive_failures: int = Field(default=0, ge=0, strict=True)
    consecutive_successes: int = Field(default=0, ge=0, strict=True)
    last_result: Result | None = None
    last_slot_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def one_streak(self):
        if self.consecutive_failures and self.consecutive_successes:
            raise ValueError("only one streak can be active")
        return self


@dataclass(frozen=True)
class Decision:
    previous_status: Status
    state: State
    applied: bool = True

    @property
    def changed(self) -> bool:
        return self.previous_status != self.state.status


def transition(current: State, observation: Observation, thresholds: Thresholds) -> Decision:
    """Unknown resets streaks, not status; >2 intervals resets consecutive evidence.

    Caller must supply the state for this check/config revision. Equal/older slots
    are ignored. This does not replace the DB unique slot and service row lock.
    """
    if current.last_slot_at is not None and observation.slot_at <= current.last_slot_at:
        return Decision(current.status, current, applied=False)
    failures, successes = current.consecutive_failures, current.consecutive_successes
    gap_limit = timedelta(seconds=2 * thresholds.interval_seconds)
    if current.last_slot_at is not None and observation.slot_at - current.last_slot_at > gap_limit:
        failures = successes = 0
    status = current.status
    result = observation.result
    if observation.vendor_indicator is not None:
        status = {
            "none": "up", "minor": "degraded", "maintenance": "degraded",
            "major": "down", "critical": "down",
        }[observation.vendor_indicator]
        failures = successes = 0
    elif result == "unknown":
        failures = successes = 0
        if observation.kind == "status_page":
            status = "unknown"
    elif result == "failure":
        failures, successes = min(failures + 1, thresholds.failure_threshold), 0
        if failures >= thresholds.failure_threshold:
            status = "down"
    elif result == "slow":
        failures = successes = 0
        if status != "down":
            status = "degraded"
    else:
        failures, successes = 0, min(successes + 1, thresholds.recovery_threshold)
        if status in {"up", "unknown"} or successes >= thresholds.recovery_threshold:
            status = "up"
    return Decision(current.status, State(
        status=status, consecutive_failures=failures, consecutive_successes=successes,
        last_result=result, last_slot_at=observation.slot_at,
    ))


IncidentAction = Literal["none", "open", "update", "resolve"]


def incident_action(
    previous: Status, current: Status, *, has_open_incident: bool, stale: bool = False,
) -> IncidentAction:
    """Caller passes CardDecision.stale; stale/unknown never resolve an outage."""
    if stale:
        return "none"
    if current in {"down", "degraded"}:
        if not has_open_incident:
            return "open"
        return "update" if previous != current else "none"
    if current == "up" and has_open_incident:
        return "resolve"
    return "none"
