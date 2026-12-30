"""Check bounded post-VAD scheduling and paired measurements offline."""

import pytest

from bench.check_tail import ARCHIVE, read, validate
from bench.tail_plan import allow, groups
from bench.adaptive import SCENES, SIZES, QUIET_MS


@pytest.mark.parametrize(
    "mode,used,times,long,expected",
    [
        ("adaptive", False, [0], True, False),
        ("once", True, [0, 300], False, False),
        ("once", False, [], True, False),
        ("once", False, [0, 50], False, True),
        ("selective", False, [0], True, True),
        ("selective", False, [0, 300], False, False),
        ("selective", False, [0, 300], True, True),
        ("selective", False, [0, 300, 379], True, False),
        ("selective", True, [0, 300], True, False),
    ],
)
def test_tail_only_uses_past_events(mode, used, times, long, expected):
    assert allow(mode, used, times, long, QUIET_MS) is expected


def test_matched_orders_and_positions():
    plans = list(groups(SIZES, SCENES))
    for i in range(3):
        assert len({p for _, p, _ in plans[i::3]}) == 3
        sequences = [cases for r, p, cases in plans if r == i]
        assert sequences[0] == sequences[1] == sequences[2]
        assert len(set(sequences[0])) == 14


def test_full_batch_only():
    rows = read(ARCHIVE)
    validate(rows)
    with pytest.raises(ValueError):
        validate(rows[:-1])
    for r in rows:
        if r["kind"] != "sample":
            continue
        tail = [o for o in r["observations"] if o["tail"]]
        assert len(tail) <= 1
        if r["scene"] in ("still", "settle") or r["policy"] == "adaptive":
            assert not tail
        elif r["policy"] == "selective" and (
            r["size"] == "short" or r["scene"] == "motion"
        ):
            assert not tail
        else:
            assert len(tail) == 1
            assert tail[0]["start_ms"] >= r["stop_ms"]
            if r["scene"] in ("motion", "double"):
                assert tail[0]["index"] + 1 < len(r["changes"])
                assert r["reply"]["inline"]


@pytest.mark.parametrize(
    "what",
    ["old_frame", "before_stop", "second_attempt", "classification", "timing", "nonce"],
)
def test_reject_bad_final_frame(what):
    rows = read(ARCHIVE)
    row = next(
        r
        for r in rows
        if r["kind"] == "sample" and r["policy"] == "once" and r["scene"] == "double"
    )
    obs = row["observations"][-1]
    if what == "old_frame":
        row["reply"]["inline"] = False
    elif what == "before_stop":
        obs["start_ms"] = row["stop_ms"] - 1
    elif what == "second_attempt":
        row["observations"].append(dict(obs))
    elif what == "classification":
        obs["tail"] = False
    elif what == "timing":
        row["clock"]["final"] -= 10
    else:
        row["nonce"] += 1
    with pytest.raises(ValueError):
        validate(rows)
