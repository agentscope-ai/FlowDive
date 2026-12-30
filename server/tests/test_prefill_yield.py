import pytest

from bench.check_switch import read_rows
from bench.check_yield import ARCHIVE, validate
from bench.prefill_yield import (
    HISTORY,
    Preparation,
    fixture,
    new_block,
    paths,
    protect,
    retain_id,
    turn,
)


def test_slices_keep_every_complete_turn():
    rows = [{"role": "system", "content": "test"}]
    for i in range(6):
        rows += turn(str(i))
    slices = paths(rows, "slice")
    assert [len(item) for item in slices] == [7, 9, 11, 13]
    assert all(
        item == rows[: len(item)] and item[-1]["role"] == "assistant" for item in slices
    )
    assert slices[-1] == rows
    assert paths(rows, "idle") == []


def test_stop_issuing_after_speech(monkeypatch):
    prep = Preparation("test")

    def fake(scope, rid, rows):
        assert prep.interrupt() == rid
        return {"prefix": 1234}

    monkeypatch.setattr("bench.prefill_yield.observe", fake)
    assert prep.run([["first"], ["next"]]) == [{"prefix": 1234}]


def test_keep_originals():
    source = HISTORY.read_text()
    frozen = fixture(522)["text"]
    assert "11300" not in frozen
    marked = retain_id(protect(frozen, source), source)
    assert "11300" in marked and "T0063 本次编号为 FD-C85F48" in marked
    assert "禁止外发" in marked and "未填表" in marked and "别写入" in marked
    with pytest.raises(ValueError):
        protect(frozen, source.replace("未填表", ""))


def test_boundary_depends_on_start():
    assert not new_block(14182, 66)
    assert new_block(14182, 3266)
    assert new_block(2111, 1)
    assert not new_block(2112, 1)


def test_yield_archive():
    rows = read_rows(ARCHIVE)
    validate(rows)
    assert [
        r["after"]["answer"].split("|")[0]
        for r in rows
        if "after" in r and not r["after"]["correct"]
    ] == ["52200310"]


@pytest.mark.parametrize(
    "change", ["duplicate", "missing", "late", "cancel", "lost", "halt", "score"]
)
def test_invalid_yield_replay(change):
    rows = read_rows(ARCHIVE)
    cut = next(r for r in rows if r.get("policy") == "cancel")
    continued = next(r for r in rows if r["kind"] == "continued")
    if change == "duplicate":
        rows.append(cut)
    elif change == "missing":
        rows.pop()
    elif change == "late":
        cut["front"]["arrival_ms"] += 500
    elif change == "cancel":
        cut["front"]["cancel"]["state"] = "cancel_requested"
    elif change == "lost":
        continued["after"]["tokens"] -= 1
    elif change == "halt":
        continued["front"]["answer"] = "write"
    else:
        continued["after"]["correct"] = False
    with pytest.raises(ValueError):
        validate(rows)
