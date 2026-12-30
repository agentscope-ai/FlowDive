from itertools import product
from pathlib import Path

import pytest

from bench.check_resume import ARCHIVE, read_rows, validate
from bench.resume_prefill import (
    END,
    LENGTH,
    Rebuild,
    appendix,
    blocks,
    turn,
)


def test_partial_is_only_for_prefill():
    base = [dict(role="system", content="settings")]
    for i in range(6):
        base += turn(str(i))
    frozen = list(base)
    plan = Rebuild(base, "single")
    first = plan.next_step()
    assert first[0] == base[:-6]
    plan.record(first, dict(prefix=4624, cached=0, ms=266))
    second = plan.next_step()
    assert 0 < second[1] < LENGTH
    partial = second[0][-1]
    assert partial["role"] == "user" and END not in partial["content"]
    assert appendix()[0]["content"].startswith(partial["content"])
    assert plan.full == base[:-6] + appendix() + base[-6:]
    assert plan.full[-7]["role"] == "assistant" and END in plan.full[-8]["content"]
    assert base == frozen


@pytest.mark.parametrize("cost,wanted", [(90, 3), (260, 2), (502, 1)])
def test_adapt_to_measured_uncached_work(cost, wanted):
    last = dict(prefix=12720, cached=8448, ms=cost)
    assert blocks("adaptive", last) == wanted
    assert blocks("single", last) == 1
    assert blocks("fixed", last) == 2


def test_resume_archive():
    rows = read_rows(ARCHIVE)
    cases = validate(rows)
    assert len(cases) == 40
    assert sum(len(r["fronts"]) for r in cases.values()) == 120


@pytest.mark.parametrize(
    "fault", ["stale", "late", "drop", "wrong", "counters", "repeated", "lost"]
)
def test_corrupt_trial(fault):
    rows = read_rows(ARCHIVE)
    r = next(r for r in rows if r.get("policy") == "fixed")
    if fault == "stale":
        r["steps"][2]["offset"] = r["steps"][1]["offset"]
    elif fault == "late":
        r["fronts"][1]["arrival_ms"] = r["steps"][1]["ms"] + 1
    elif fault == "drop":
        r["fronts"].pop()
    elif fault == "wrong":
        r["correct"] = not r["correct"]
    elif fault == "counters":
        r["after"]["tokens"] -= 1
    elif fault == "repeated":
        rows.append(r)
    else:
        rows.pop()
    with pytest.raises(ValueError):
        validate(rows)


def test_evidence_probe_archive():
    rows = read_rows(Path(ARCHIVE).with_name("h20-resume-evidence.jsonl"))
    expected = set(product(range(3), ("cold", "whole", "fixed", "late_reference")))
    for r in rows:
        expected.remove((r["rep"], r["plan"]))
        if r["plan"] in ("cold", "late_reference"):
            assert r["cached"] == 0 and not r["steps"]
        else:
            assert r["steps"][0]["cached"] == 0
        assert r["correct"] is (
            r["answer"] == "FD-C85F48|11300|12120|D8|hold|red|red|松树|月亮"
            and r["stop"] == "stop"
        )
    assert not expected
