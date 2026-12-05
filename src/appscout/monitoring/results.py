"""Internal contracts, independent of public API/ORM enums.

Adapters classify raw I/O; the transition engine consumes only observations.
Simulated values must never be submitted as real observations; a future overlay
belongs outside this contract and outside the persistent measurement history.
"""

import json
from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue, model_validator

Result = Literal["success", "slow", "failure", "unknown"]
Status = Literal["up", "degraded", "down", "unknown"]
VendorIndicator = Literal["none", "minor", "major", "critical", "maintenance"]


class Observation(BaseModel):
    """A finished availability probe, not a breach or a synthetic override.

    HTTP adapters map expected 2xx to success/slow, timeout/TCP/target DNS/5xx
    to failure, and 429/TLS/policy/config/ambiguous responses to unknown.
    Local infrastructure failures must be distinguishable through error_code.
    Redirects are classified only after safe handling by the future adapter.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")
    check_id: UUID
    config_revision: int = Field(ge=1, strict=True)
    kind: Literal["http", "status_page", "rss"]
    slot_at: AwareDatetime
    started_at: AwareDatetime
    finished_at: AwareDatetime
    result: Result
    http_status: int | None = Field(default=None, ge=100, le=599, strict=True)
    latency_ms: int | None = Field(default=None, ge=0, strict=True)
    vendor_indicator: VendorIndicator | None = None
    error_code: str | None = Field(default=None, min_length=1, max_length=100)
    detail: dict[str, JsonValue] = Field(default_factory=dict)

    @model_validator(mode="after")
    def consistent(self):
        if self.finished_at < self.started_at:
            raise ValueError("finished_at precedes started_at")
        if len(json.dumps(self.detail, ensure_ascii=False, allow_nan=False).encode()) > 4096:
            raise ValueError("detail exceeds 4096 UTF-8 bytes")
        if self.vendor_indicator is not None:
            expected = {
                "none": "success", "minor": "slow", "maintenance": "slow",
                "major": "failure", "critical": "failure",
            }[self.vendor_indicator]
            if self.kind != "status_page" or self.result != expected:
                raise ValueError("vendor indicator requires a matching official observation")
        if self.kind == "status_page" and self.result != "unknown" and not self.vendor_indicator:
            raise ValueError("confirmed official observation requires vendor indicator")
        return self


class BreachPayload(BaseModel):
    """Separate source metadata; never passed through availability transitions.

    Severity is deliberately absent: it is a future local classification policy.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")
    service_domain: str = Field(min_length=1, max_length=253)
    source: Literal["hibp"] = "hibp"
    external_name: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=255)
    published_at: AwareDatetime
    modified_at: AwareDatetime
    breach_date: date | None = None
    pwn_count: int | None = Field(default=None, ge=0, strict=True)
    data_classes: tuple[str, ...] = ()


class Thresholds(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    failure_threshold: int = Field(default=3, ge=1, le=20, strict=True)
    recovery_threshold: int = Field(default=2, ge=1, le=20, strict=True)
    interval_seconds: int = Field(default=60, ge=30, le=86400, strict=True)
