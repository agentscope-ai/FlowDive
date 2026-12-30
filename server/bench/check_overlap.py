"""Validate a complete replay before producing the per-request CSV."""

import argparse
import csv
import json
from itertools import product
import sys

from bench.overlap import plans


def validate(rows, repeats, interrupt):
    expected = set(product(range(repeats), ("short", "cross"), plans(interrupt)))
    ids = set()
    for r in rows:
        key = (
            r["rep"],
            r["size"],
            (r["mode"], bool(r["change"]), r["policy"], r["delay"]),
        )
        if key not in expected or r["index"] in ids:
            raise ValueError(f"Duplicate or unexpected case {key}")
        expected.remove(key)
        ids.add(r["index"])
        if r["right"] != r["rep"] % 2 or r["result"] not in (
            "correct",
            "wrong",
            "outside",
            "invalid",
        ):
            raise ValueError(f"Invalid target or result {key}")
        if r["complete_ms"] < r["sent_ms"] or (
            r["first_ms"] is not None
            and not r["sent_ms"] <= r["first_ms"] <= r["complete_ms"]
        ):
            raise ValueError(f"Invalid timing {key}")
        if r["result"] == "correct" and r["stop"] != "stop":
            raise ValueError("A truncated action cannot count as correct")
        if r["change"] and not r["inline"]:
            raise ValueError("New frame was not sent")
        if r["mode"] == "direct":
            continue
        if r["state"] not in ("finished", "cancelled"):
            raise ValueError("Unsettled request")
        if r["policy"] != "cancel" and r["ack"] != "skip":
            raise ValueError("Unexpected cancellation")
        if r["policy"] == "wait" and r["sent_ms"] < r["old_end_ms"]:
            raise ValueError("Wait policy sent early")
        if (
            interrupt
            and r["old_eligible"]
            and (r["old_decision_ms"] is None or r["old_decision_ms"] > 0)
        ):
            raise ValueError("An obsolete action passed the local gate")
    if expected:
        raise ValueError(f"Missing {len(expected)} samples")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repeats", type=int, default=6)
    p.add_argument("--interrupt", action="store_true")
    args = p.parse_args()
    rows = [json.loads(line) for line in sys.stdin]
    validate(rows, args.repeats, args.interrupt)
    fields = dict.fromkeys(key for r in rows for key in r)
    writer = csv.DictWriter(sys.stdout, fieldnames=list(fields), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    main()
