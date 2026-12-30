"""Offline regression checks. No AppKit, account, audio fixture or server required."""

import csv
from pathlib import Path
from statistics import median

import pytest

from bench.check_voice import validate


def measurements(filename):
    def read(value):
        if value == "":
            return None
        if value.isidentifier():
            return value
        return float(value) if "." in value else int(value)

    with (Path(__file__).resolve().parents[1] / "docs" / filename).open() as f:
        return [dict((k, read(v)) for k, v in r.items()) for r in csv.DictReader(f)]


@pytest.mark.parametrize(
    ("kind", "filename"),
    [
        ("voice", "h20-voice.csv"),
        ("refresh", "h20-voice-refresh.csv"),
        ("panel", "mac-panel.csv"),
        ("barge", "voice-barge.csv"),
    ],
)
def test_complete_records_only(kind, filename):
    rows = measurements(filename)
    validate(kind, rows)
    for invalid in (rows[:-1], [rows[0], *rows]):
        with pytest.raises(ValueError):
            validate(kind, invalid)


def test_confirmations_and_corrections_are_distinct():
    rows = measurements("h20-voice.csv")
    stable = [r for r in rows if r["scenario"] == "stable"]
    assert len(stable) == 24
    assert all(r["result"] == "confirmed" and r["color"] == "blue" for r in stable)
    assert round(median(r["receipt_ms"] for r in stable), 1) == 777.8
    late = [r for r in rows if r["number"] == 2 and r["result"] == "stale"]
    assert len(late) == 2
    near = next(
        r for r in rows if r["local_new_at_check"] and not r["cloud_new_at_check"]
    )
    assert near["second_local_ms"] < near["done_ms"] < near["second_cloud_ms"]
    assert near["result"] == "superseded"
    followup = measurements("h20-voice-refresh.csv")
    updated = [r for r in followup if r["number"] == 2 and r["capture_ms"] > 0]
    assert len(updated) == 6
    assert all(r["result"] == "confirmed" and r["color"] == "green" for r in updated)
    updated[0]["capture_ms"] = -1
    with pytest.raises(ValueError, match="fresh observation"):
        validate("refresh", followup)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("local_new_at_check", 1),
        ("cloud_new_at_check", 1),
        ("duplicate", "sent"),
        ("frame_ms", 1),
        ("packets", 0),
    ],
)
def test_reject_unsafe_or_unverified_dispatch(field, value):
    rows = measurements("h20-voice.csv")
    rows[0][field] = value
    with pytest.raises(ValueError):
        validate("voice", rows)
