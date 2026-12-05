from datetime import UTC, datetime, timedelta

import pytest

from appscout.monitoring.aggregation import CheckSnapshot, aggregate

NOW = datetime(2026, 11, 18, tzinfo=UTC)


@pytest.mark.parametrize("primary", ["up", "degraded", "down", "unknown"])
@pytest.mark.parametrize("extra", ["up", "degraded", "down", "unknown"])
def test_primary_extra_matrix(primary, extra):
    checks = [
        CheckSnapshot(purpose="primary", status=primary, checked_at=NOW),
        CheckSnapshot(purpose="extra", status=extra, checked_at=NOW),
    ]
    expected = "degraded" if primary == "up" and extra in {"down", "degraded"} else primary
    assert aggregate(checks, now=NOW).status == expected
    assert not aggregate(checks, now=NOW).stale


@pytest.mark.parametrize("age,expected", [(120, "degraded"), (121, "up"), (-1, "up")])
def test_stale_extra_is_ignored(age, expected):
    checks = [
        CheckSnapshot(purpose="primary", status="up", checked_at=NOW),
        CheckSnapshot(purpose="extra", status="down", checked_at=NOW - timedelta(seconds=age)),
    ]
    result = aggregate(checks, now=NOW)
    assert result.status == expected
    assert result.stale_extra_count == (age != 120)


def test_missing_primary_and_breach_cannot_confirm_availability():
    result = aggregate([
        CheckSnapshot(purpose="extra", status="up", checked_at=NOW),
        CheckSnapshot(purpose="breach", status="down", checked_at=NOW),
    ], now=NOW)
    assert result.status == "unknown" and result.stale


def test_stale_primary_preserves_status_and_marks_freshness():
    result = aggregate([
        CheckSnapshot(purpose="primary", status="up", checked_at=NOW - timedelta(seconds=121)),
        CheckSnapshot(purpose="breach", status="down", checked_at=NOW),
        CheckSnapshot(purpose="extra", status="down", checked_at=NOW, enabled=False),
    ], now=NOW)
    assert result.status == "up" and result.stale


def test_no_observations_and_disabled_primary():
    for checks in [[], [CheckSnapshot(purpose="primary", status="up", enabled=False)]]:
        result = aggregate(checks, now=NOW)
        assert result.status == "unknown" and result.stale
    result = aggregate([CheckSnapshot(purpose="primary")], now=NOW)
    assert result.status == "unknown" and result.stale


def test_duplicate_primary_and_naive_now_are_rejected():
    with pytest.raises(ValueError, match="multiple"):
        aggregate([CheckSnapshot(purpose="primary")] * 2, now=NOW)
    with pytest.raises(ValueError, match="timezone"):
        aggregate([], now=NOW.replace(tzinfo=None))
