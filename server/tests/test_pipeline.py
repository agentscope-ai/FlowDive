from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from bench.check_pipeline import ARCHIVE, read, validate, validate_guards
from bench.pipeline import dispatch

CONTROLS = ARCHIVE.with_name("mac-pipeline-guards.jsonl")


def test_archived_pipeline():
    groups = validate(read())
    validate_guards(read(CONTROLS))
    steps = [s for runs in groups.values() for r in runs for s in r["steps"]]
    assert len(steps) == 192 and all(s["correct"] for s in steps)
    assert sum(bool(s["stale"]) for s in steps) == 16


def test_dispatch_gate_does_not_touch_an_inactive_panel():
    target = SimpleNamespace(
        ticket=Mock(return_value=2), fire=Mock(return_value="sent")
    )
    reply = dict(answer="click:320,368", stop="stop")
    assert dispatch(target, 2, reply, 0, active=False) == "revoked"
    assert dispatch(target, 2, reply, float("inf")) == "early"
    target.ticket.assert_not_called()
    assert dispatch(target, 1, reply, 0) == "stale"
    target.fire.assert_not_called()
    assert dispatch(target, 2, reply, 0) == "sent"
    target.fire.assert_called_once_with(reply["answer"], "stop", 2)


@pytest.mark.parametrize(
    "fault",
    [
        "early",
        "partial",
        "late",
        "replay",
        "history",
        "gap",
        "duplicate",
        "missing",
        "score",
        "badref",
    ],
)
def test_invalid_chain(fault):
    rows = read()
    s = next(r for r in rows if r["mode"] == "replace")["steps"][1]
    if fault == "early":
        s["click_ms"] = 120
    elif fault == "partial":
        s["reply"]["stop"] = "length"
    elif fault == "late":
        s["invalid"] = False
    elif fault == "replay":
        s["repeated"] = "sent"
    elif fault == "history":
        s["reply"]["tokens"] = 1
    elif fault == "gap":
        s["gap_ms"] = s["click_ms"] - 1
    elif fault == "duplicate":
        rows.append(rows[0])
    elif fault == "missing":
        rows.pop()
    elif fault == "score":
        s["correct"] = False
    else:
        s["reply"]["inline"] = False
    with pytest.raises(ValueError):
        validate(rows)


@pytest.mark.parametrize("fault", ["focus", "pause", "release", "missing"])
def test_invalid_release(fault):
    rows = read(CONTROLS)
    if fault == "missing":
        rows.pop()
    else:
        row = next(r for r in rows if r["case"] == fault)
        if fault == "focus":
            row["same_ticket"] = True
        elif fault == "pause":
            row["callbacks"] = 1
        else:
            row["marked"] = False
    with pytest.raises(ValueError):
        validate_guards(rows)
