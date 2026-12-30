from copy import deepcopy

import pytest

from bench.check_switch import ARCHIVE, read_rows, validate
from bench.context_switch import evidence, restore_receipt, verify


def test_h20_switch_archive():
    rows = read_rows(ARCHIVE)
    validate(rows)
    assert len(rows) == 142
    assert sum(r.get("correct") is False for r in rows) == 22
    repaired = [r for r in rows if r["kind"] == "receipt"]
    assert len(repaired) == 6 and all(r["correct"] for r in repaired)


def test_receipt_preserves_only_the_recorded_result():
    rows = read_rows(ARCHIVE)
    prior = next(r["text"] for r in rows if r["kind"] == "summary" and r["seed"] == 522)
    assert evidence(prior) == ["price"]
    repaired = restore_receipt(prior)
    assert not evidence(repaired)
    assert repaired.startswith(prior)
    assert "T0066 " in repaired and "D7/v2/out/result.md" in repaired
    assert "T0067" not in repaired and "T0069" not in repaired


def test_switch_requires_all_eight_fields_and_finished_generation():
    answer = "FD-C85F48|100|11300|11730|C5|hold|red|green"
    assert verify(answer, "stop", 11730, "green", "red")
    assert not verify(answer, "length", 11730, "green", "red")
    assert not verify(answer, "stop", 11743, "green", "red")
    assert not verify(answer, "stop", 11730, "red", "green")
    assert not verify(answer.replace("hold", "write"), "stop", 11730, "green", "red")


@pytest.mark.parametrize(
    "fault", ["crossing", "missing", "duplicate", "score", "warm", "during", "race"]
)
def test_reject_invalid_record(fault):
    rows = read_rows(ARCHIVE)
    trial = next(r for r in rows if r.get("mode") == "catchup")
    if fault == "crossing":
        rows[1]["prefix"] = 400000
    elif fault == "missing":
        rows.pop()
    elif fault == "duplicate":
        rows.append(deepcopy(trial))
    elif fault == "score":
        trial["correct"] = not trial["correct"]
    elif fault == "warm":
        trial["extra"] = None
    elif fault == "during":
        trial["during"] = False
    else:
        busy = next(r for r in rows if r.get("mode") == "busy")
        busy["arrival_ms"] = busy["base"]["ms"] + 1
    with pytest.raises(ValueError):
        validate(rows)
