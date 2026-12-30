"""Check two-turn voice recordings offline without AppKit or API access."""

import argparse
from itertools import product
import json
from pathlib import Path
from statistics import median

from bench.check_pipeline import check_reply
from bench.overlap import judge

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/mac-voice-loop.jsonl"
MODES = ("drain", "vad", "local")


def read(path=ARCHIVE):
    return [json.loads(line) for line in path.read_text().splitlines()]


def validate(rows):
    expected = set(product(range(4), MODES))
    for case in rows:
        pair = case["rep"], case["policy"]
        if (
            case["kind"] != "loop"
            or pair not in expected
            or case["calls"] != 2
            or len(case["turns"]) != 2
        ):
            raise ValueError("Invalid or repeated voice session")
        expected.remove(pair)
        rep, mode = pair
        a, b = case["turns"]
        for i, t in enumerate((a, b)):
            r = t["reply"]
            w = t["warm"]
            check_reply(r)
            if not (
                0
                <= t["onset_ms"]
                <= t["vad_ms"]
                <= t["capture_ms"]
                <= w["reg_ms"]
                <= w["done_ms"]
                and t["onset_ms"]
                <= t["end_ms"]
                <= t["stop_ms"]
                <= t["final_ms"]
                <= r["sent_ms"]
                and (r["inline"] or w["reg_ms"] <= r["sent_ms"])
                and r["done_ms"]
                <= t["receipt_ms"]
                <= t["verified_ms"]
                <= t["tts_ms"]
                <= t["pcm_ms"]
                <= t["until_ms"]
                and 0 <= w["cached"] <= w["tokens"]
            ):
                raise ValueError("Invalid voice, picture or receipt order")
            blue = rep % 2 ^ (rep // 2 if i else 0)
            if not (
                ("蓝", "绿")[i] in t["text"]
                and t["blue"] == blue
                and t["selected"] == blue ^ i
                and judge(r["answer"], r["stop"], t["selected"]) == "correct"
                and t["duplicate"] == "stale"
                and 0 <= t["pixel"] < 40
                and t["packets"] > 0
            ):
                raise ValueError("Wrong or duplicate action")
            if i or mode == "drain":
                if (
                    t["cut_ms"] is not None
                    or t["queued_ms"] is not None
                    or t["rejected"]
                ):
                    raise ValueError("Unexpected audio interruption")
        if b["reply"]["tokens"] <= a["reply"]["tokens"] or b["onset_ms"] < a["pcm_ms"]:
            raise ValueError("Missing earlier turn")
        if mode == "drain":
            if a["until_ms"] > b["onset_ms"]:
                raise ValueError("Audio had not drained")
        else:
            source = b["vad_ms" if mode == "vad" else "onset_ms"]
            if not (
                a["cut_ms"] is not None
                and source <= a["cut_ms"] == a["until_ms"] <= b["capture_ms"]
                and a["queued_ms"] > 0
            ):
                raise ValueError("Incorrect cut time or empty queue")
    if expected:
        raise ValueError("Missing voice sessions")


def report(rows):
    validate(rows)
    turns = [t for row in rows for t in row["turns"]]
    for key in ("final_ms", "receipt_ms", "verified_ms", "pcm_ms"):
        values = [t[key] - t["end_ms"] for t in turns]
        print(
            key,
            "min, median, max",
            *(round(v, 2) for v in (min(values), median(values), max(values))),
        )
    print(
        "prefill before final",
        sum(t["warm"]["done_ms"] <= t["final_ms"] for t in turns),
    )
    print("positive KV hits", sum(t["reply"]["cached"] > 0 for t in turns))
    for mode in MODES[1:]:
        pairs = [r["turns"] for r in rows if r["policy"] == mode]
        print(
            mode,
            "cut delays",
            [round(a["cut_ms"] - b["onset_ms"], 3) for a, b in pairs],
            "queued",
            [a["queued_ms"] for a, b in pairs],
            "rejected",
            [a["rejected"] for a, b in pairs],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    report(read(parser.parse_args().archive))
