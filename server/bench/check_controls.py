"""Validate complete serial trials and emit a portable, numeric CSV."""

import argparse
import csv
import json
import sys
from collections import Counter
from itertools import groupby


def check(rows, scores=False):
    if not rows:
        raise ValueError("No records")
    seen = set()
    for key, group in groupby(rows, lambda r: (r["case"], r.get("blocks"))):
        batch = list(group)
        if key in seen or [r["trial"] for r in batch] != list(
            range(12 if scores else 37)
        ):
            raise ValueError(f"Missing, split or duplicate group {key}")
        seen.add(key)
        if len({r["tokens"] for r in batch}) != 1:
            raise ValueError(f"Prompt drift in {key}")
        if scores:
            if any(r["gap"] < 0 or r["best"] > 0 for r in batch):
                raise ValueError("Invalid log probabilities")
            continue
        if Counter(r["mode"] for r in batch) != Counter(
            ref=1, aa1=6, aa2=6, full=12, reuse=12
        ):
            raise ValueError(f"Incomplete controls in {key}")
        if (
            len(
                {
                    (r["cached"], r["size"], r["piece_tokens"], r["images"])
                    for r in batch
                }
            )
            != 1
        ):
            raise ValueError(f"Changing input or cache budget in {key}")
        for r in batch:
            fraction = 1 if r["mode"] == "reuse" else 0
            if (
                r["hits"] != fraction * r["segments"]
                or r["saved_tokens"] != fraction * r["piece_tokens"]
            ):
                raise ValueError(f"Unexpected segment hit count in {key}")
            if r["images"] and r["images"] != int(key[0].split("_")[1]):
                raise ValueError(f"Image count mismatch in {key}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scores", action="store_true")
    args = parser.parse_args()
    rows = [json.loads(line) for line in sys.stdin]
    check(rows, args.scores)
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    main()
