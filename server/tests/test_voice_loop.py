"""Regression checks for synthetic two-turn sessions. No live services."""

import pytest

from bench.check_voice_loop import read, validate


def test_sessions_cover_the_full_matrix():
    rows = read()
    validate(rows)
    for invalid in (rows[:-1], [*rows, rows[0]]):
        with pytest.raises(ValueError):
            validate(invalid)
    turns = [t for row in rows for t in row["turns"]]
    assert len(turns) == 24
    assert all(t["warm"]["done_ms"] <= t["final_ms"] for t in turns)
    assert all(not t["reply"]["inline"] for t in turns)


@pytest.mark.parametrize(
    "idx,key,bad",
    [
        (1, "text", "蓝色"),
        (1, "duplicate", "sent"),
        (1, "pixel", 255),
        (1, "tts_ms", 0),
        (0, "cut_ms", 1),
        (0, "queued_ms", 0),
        (1, "cut_ms", 1),
    ],
)
def test_validate_rejects_unverified_action_or_invalid_audio(idx, key, bad):
    rows = read()
    row = next(r for r in rows if r["policy"] == "vad")
    row["turns"][idx][key] = bad
    with pytest.raises(ValueError):
        validate(rows)


def test_prefill_completion_and_kv_hits_are_independent():
    rows = read()
    row = next(r for r in rows if r["policy"] == "local")
    turn = row["turns"][0]
    turn["warm"]["done_ms"] = turn["final_ms"] + 1
    turn["reply"]["cached"] = 0
    validate(rows)
    turn["warm"]["reg_ms"] = turn["reply"]["sent_ms"] + 1
    with pytest.raises(ValueError):
        validate(rows)
