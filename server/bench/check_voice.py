"""Check complete synthetic runs before exporting their measurements."""

import argparse
import csv
from itertools import product
import json
import math
import sys

from bench.voice_cases import plan


def check_voice(rows, refresh=False):
    offset, cases = plan(refresh)
    pending = set(range(offset, offset + len(cases)))
    rows = iter(rows)
    for row in rows:
        index = row["index"]
        number = row["number"]
        if index not in pending or number != 1:
            raise ValueError("Unexpected case or repeated first turn")
        pending.remove(index)
        expected = cases[index - offset]
        count = row["finals"]
        if count not in (1, 2) or count == 2 and not row["gap"]:
            raise ValueError("Unexpected number of ASR finals")
        group = [row]
        if count == 2:
            following = next(rows, None)
            if not following or following["index"] != index or following["number"] != 2:
                raise ValueError("Missing correction")
            group.append(following)
        for r in group:
            if (
                r["mode"],
                r["size"],
                r["blue_side"],
                r["gap"],
                r["scenario"],
                r["requested_tts"],
            ) != expected:
                raise ValueError("Case does not match plan")
            if r["segment"] != r["number"] or r["finals"] != count:
                raise ValueError("Unaligned turn")
            if (
                r["done_ms"] < r["final_ms"]
                or abs(r["done_ms"] - r["final_ms"] - r["model_ms"]) > 0.002
            ):
                raise ValueError("Inconsistent timing")
            if r["result"] not in (
                "confirmed",
                "wrong",
                "superseded",
                "stale",
                "invalid",
                "outside",
                "not_sent",
            ):
                raise ValueError("Unknown decision")
            sent = r["result"] in ("confirmed", "wrong")
            if sent:
                if (
                    r["local_new_at_check"]
                    or r["cloud_new_at_check"]
                    or r["scenario"] == "changed"
                ):
                    raise ValueError("Obsolete action reached target")
                if (
                    r["duplicate"] != "stale"
                    or not r["done_ms"] <= r["receipt_ms"] <= r["frame_ms"]
                ):
                    raise ValueError("Invalid callback or repeated action")
            elif any(
                r[key] is not None for key in ("receipt_ms", "frame_ms", "duplicate")
            ):
                raise ValueError("Unexpected effect")
            if r["requested_tts"] and r["result"] == "confirmed" and not r["packets"]:
                raise ValueError("Missing audio")
            if r["packets"]:
                if (
                    not r["requested_tts"]
                    or r["result"] != "confirmed"
                    or r["tts_ms"] < 0
                    or abs(r["audio_ms"] - r["frame_ms"] - r["tts_ms"]) > 0.1
                ):
                    raise ValueError("Unexpected audio")
            elif r["audio_ms"] is not None or r["tts_ms"] is not None:
                raise ValueError("Unexpected audio timing")
            if r["number"] == 2 and group[0]["result"] == "confirmed":
                if refresh and (
                    r["capture_ms"] < r["final_ms"] or r["warm_ms"] is not None
                ):
                    raise ValueError("No fresh observation after receipt")
                if not refresh and sent:
                    raise ValueError("Reused spent ticket")
    if pending:
        raise ValueError("Missing speech runs")


def validate(kind, rows):
    if kind in ("voice", "refresh"):
        check_voice(rows, kind == "refresh")
    elif kind == "panel":
        cases = ("valid", "focus", "twin", "swap", "repeat")
        if [(r["rep"], r["case"]) for r in rows] != list(product(range(6), cases)):
            raise ValueError("Incomplete panel matrix")
        for r in rows:
            if (
                r["callbacks"] != (r["case"] == "valid")
                or r["native_match"] != r["callbacks"]
            ):
                raise ValueError("Unexpected dispatch")
            if r["case"] in ("focus", "twin") and not r["visual_match"]:
                raise ValueError("Expected identical pixels")
            if (
                r["window_match"] != (r["case"] != "twin")
                or r["case"] == "focus"
                and r["focus_match"]
            ):
                raise ValueError("Incorrect window or focus")
    elif kind == "barge":
        if [r["trial"] for r in rows] != list(range(4)):
            raise ValueError("Incomplete interruptions")
        if any(
            r["packets"] < 1 or r["queued_ms"] <= 0 or r["sentences_started"] != 1
            for r in rows
        ):
            raise ValueError("No queued speech or second sentence started")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("voice", "refresh", "barge", "panel"))
    args = parser.parse_args()
    rows = [json.loads(line) for line in sys.stdin]
    validate(args.kind, rows)
    for row in rows:
        for key, val in row.items():
            if not key.isidentifier() or (
                val is not None
                and not (
                    isinstance(val, (int, float))
                    and math.isfinite(val)
                    or isinstance(val, str)
                    and val.isidentifier()
                    and key
                    in (
                        "size",
                        "mode",
                        "scenario",
                        "color",
                        "duplicate",
                        "result",
                        "case",
                    )
                )
            ):
                raise ValueError("Unexpected export field")
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    main()
