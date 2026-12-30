"""No desktop, SSH connection, paid APIs or GPU required."""

import pytest

from bench.adaptive import BLOCK, QUIET_MS, select
from bench.check_adaptive import ARCHIVE, correct, gpu_ms, read, validate


@pytest.mark.parametrize(
    ("age", "stop", "prefix", "result"),
    [
        (QUIET_MS - 1, False, BLOCK + 100, None),
        (QUIET_MS, True, BLOCK, None),
        (QUIET_MS, False, None, "vision"),
        (QUIET_MS, False, BLOCK - 1, "vision"),
        (QUIET_MS, False, BLOCK, "image"),
    ],
)
def test_selection_has_no_future_input(age, stop, prefix, result):
    assert select("adaptive", age, stop, prefix) == result


def test_complete_groups():
    rows = read(ARCHIVE)
    validate(rows)
    for incomplete in (rows[:-1], rows + [rows[0]], [*rows[:2], rows[3], *rows[3:]]):
        with pytest.raises(ValueError):
            validate(incomplete)


def test_only_successful_first_click_counts():
    rows = read(ARCHIVE)
    row = next(r for r in rows if r["kind"] == "sample" and correct(r))
    row["selected"] = 1 - row["blue"]
    assert not correct(row)
    with pytest.raises(ValueError):
        validate(rows)


@pytest.mark.parametrize(
    "failure", ["stale", "order", "receipt", "late", "meter", "future"]
)
def test_reject_invalid_measurements(failure):
    rows = read(ARCHIVE)
    group = [r for r in rows if r["kind"] == "sample" and r["policy"] == "adaptive"]
    row = next(r for r in group if r["scene"] == "surprise")
    if failure == "stale":
        row["reply"]["inline"] = False
    elif failure == "order":
        row["observations"][0]["start_ms"] = 0
    elif failure == "receipt":
        row["duplicate"] = "sent"
    elif failure == "late":
        row["received_ms"] = row["wake_ms"] - 1
    elif failure == "meter":
        next(r for r in rows if r["kind"] == "meter")["samples"].clear()
    else:
        row["estimate"] = row["reply"]["tokens"] + 10000
    with pytest.raises(ValueError):
        validate(rows)


def test_interval_integral_clips_last_sample():
    w = dict(
        energy_mj=1,
        duration_us=350000,
        samples=[(100000, 20), (300000, 50), (500000, 100)],
    )
    assert gpu_ms(w) == 170
    w["samples"][1] = (300000, 101)
    with pytest.raises(ValueError):
        gpu_ms(w)


def test_interrupted_batch_cannot_enter_paired_comparison():
    prior = read(ARCHIVE.with_name("mac-adaptive-interrupted.jsonl"))
    assert sum(r["kind"] == "sample" for r in prior) == 69
    with pytest.raises(ValueError, match="metered groups"):
        validate(prior)


def test_future_swap_cannot_change_the_initial_decision():
    rows = [
        r for r in read(ARCHIVE) if r["kind"] == "sample" and r["policy"] == "adaptive"
    ]
    for r in rows:
        obs = r["observations"]
        if r["scene"] in ("still", "surprise"):
            assert len(obs) == 1 and obs[0]["index"] == 0
            assert obs[0]["start_ms"] < 550
            assert obs[0]["mode"] == ("image" if r["size"] == "cross" else "vision")
        elif r["scene"] in ("late", "motion"):
            assert not obs
        else:
            assert len(obs) == 1 and obs[0]["index"] == 2
