from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from appscout.monitoring.results import BreachPayload, Observation, Thresholds
from appscout.monitoring.state_machine import State, incident_action, transition

NOW = datetime(2026, 11, 18, tzinfo=UTC)
CHECK = uuid4()


def observation(result="success", slot=0, **overrides):
    return Observation(**{
        "check_id": CHECK, "config_revision": 1, "kind": "http",
        "slot_at": NOW + timedelta(seconds=slot), "started_at": NOW,
        "finished_at": NOW + timedelta(seconds=1), "result": result, **overrides,
    })


@pytest.mark.parametrize("status,expected", [
    ("unknown", ["up", "degraded", "unknown", "unknown"]),
    ("up", ["up", "degraded", "up", "up"]),
    ("degraded", ["degraded", "degraded", "degraded", "degraded"]),
    ("down", ["down", "down", "down", "down"]),
])
@pytest.mark.parametrize("index,result", list(enumerate(["success", "slow", "failure", "unknown"])))
def test_all_state_input_pairs(status, expected, index, result):
    current = State(status=status)
    decision = transition(current, observation(result), Thresholds())
    assert decision.state.status == expected[index]
    assert decision.changed == (status != expected[index])
    assert current == State(status=status)


@pytest.mark.parametrize("failure,recovery", [(1, 1), (3, 2), (20, 20)])
def test_failure_and_recovery_thresholds(failure, recovery):
    thresholds = Thresholds(failure_threshold=failure, recovery_threshold=recovery)
    state = State(status="up")
    for index in range(failure):
        state = transition(state, observation("failure", index * 60), thresholds).state
        assert state.status == ("down" if index == failure - 1 else "up")
    for index in range(recovery):
        state = transition(state, observation("success", (failure + index) * 60), thresholds).state
        assert state.status == ("up" if index == recovery - 1 else "down")


@pytest.mark.parametrize("result", ["unknown", "slow", "success"])
def test_interruption_resets_failure_streak(result):
    state = State(status="up", consecutive_failures=2, last_slot_at=NOW)
    state = transition(state, observation(result, 60), Thresholds()).state
    assert state.consecutive_failures == 0
    state = transition(state, observation("failure", 120), Thresholds()).state
    assert state.status != "down" and state.consecutive_failures == 1


@pytest.mark.parametrize("result", ["unknown", "slow", "failure"])
def test_interruption_resets_recovery_streak(result):
    state = State(status="down", consecutive_successes=1, last_slot_at=NOW)
    state = transition(state, observation(result, 60), Thresholds()).state
    state = transition(state, observation("success", 120), Thresholds()).state
    assert state.status == "down" and state.consecutive_successes == 1


@pytest.mark.parametrize("slot,count,status", [(120, 3, "down"), (121, 1, "up")])
def test_gap_boundary(slot, count, status):
    state = State(status="up", consecutive_failures=2, last_slot_at=NOW)
    decision = transition(state, observation("failure", slot), Thresholds())
    assert decision.state.status == status
    assert decision.state.consecutive_failures == count


@pytest.mark.parametrize("slot", [-60, 0])
def test_equal_and_old_slots_are_not_applied(slot):
    state = State(status="up", consecutive_failures=2, last_slot_at=NOW)
    decision = transition(state, observation("failure", slot), Thresholds())
    assert decision.state is state
    assert not decision.applied and not decision.changed


@pytest.mark.parametrize("vendor,result,status", [
    ("none", "success", "up"), ("minor", "slow", "degraded"),
    ("major", "failure", "down"), ("critical", "failure", "down"),
    ("maintenance", "slow", "degraded"),
])
@pytest.mark.parametrize("initial", ["up", "down", "unknown", "degraded"])
def test_official_status_is_immediate(vendor, result, status, initial):
    decision = transition(State(status=initial), observation(
        result, kind="status_page", vendor_indicator=vendor,
    ), Thresholds(failure_threshold=20, recovery_threshold=20))
    assert decision.state.status == status
    assert decision.state.consecutive_failures == decision.state.consecutive_successes == 0


def test_unavailable_vendor_api_makes_current_global_status_unknown():
    state = State(status="up")
    for index in range(5):
        state = transition(state, observation(
            "unknown", index * 60, kind="status_page", error_code="timeout",
        ), Thresholds()).state
    assert state.status == "unknown"


@pytest.mark.parametrize("changes", [
    {"config_revision": 0}, {"slot_at": datetime(2026, 11, 18)},
    {"finished_at": NOW - timedelta(seconds=1)}, {"http_status": 600},
    {"latency_ms": -1}, {"error_code": "x" * 101}, {"detail": {"x": "\u00e9" * 3000}},
    {"kind": "breach"}, {"kind": "status_page"},
    {"vendor_indicator": "major"},
    {"kind": "status_page", "result": "unknown", "vendor_indicator": "major"},
])
def test_invalid_observation_rejected(changes):
    with pytest.raises(ValidationError):
        observation(**changes)


@pytest.mark.parametrize("field", ["failure_threshold", "recovery_threshold"])
@pytest.mark.parametrize("value", [0, 21, True])
def test_threshold_bounds(field, value):
    with pytest.raises(ValidationError):
        Thresholds(**{field: value})


def test_breach_contract_is_separate():
    payload = BreachPayload(
        service_domain="example.com", external_name="Example", title="Published breach",
        published_at=NOW, modified_at=NOW,
    )
    assert not hasattr(payload, "result")
    with pytest.raises(ValidationError):
        Observation.model_validate(payload.model_dump())


@pytest.mark.parametrize("previous,current,opened,expected", [
    ("up", "down", False, "open"), ("up", "degraded", False, "open"),
    ("degraded", "down", True, "update"), ("down", "degraded", True, "update"),
    ("down", "down", True, "none"), ("down", "unknown", True, "none"),
    ("down", "up", True, "resolve"), ("unknown", "up", False, "none"),
])
def test_incident_lifecycle(previous, current, opened, expected):
    assert incident_action(previous, current, has_open_incident=opened) == expected


@pytest.mark.parametrize("status", ["up", "down", "degraded", "unknown"])
def test_stale_data_cannot_change_incident(status):
    assert incident_action("down", status, has_open_incident=True, stale=True) == "none"
