"""Join serialized same-host replay intervals, fail closed on missing measurements."""

import argparse
import csv
import json
import sys
from bisect import bisect_left
from collections import defaultdict
from itertools import groupby
from pathlib import Path


def measure(row, spans, paired):
    start, built, first, finish = (
        row[k] for k in ("start", "built", "first", "finish")
    )
    by = defaultdict(list)
    for begin, end, name, us in spans:
        if start <= begin < first:
            by[name].append((begin, end, us))

    def one(label):
        if len(by[label]) != 1:
            raise ValueError(f"Expected exactly one {label} interval")
        return by[label][0]

    def duration(interval):
        a, b, _ = interval
        return round((b - a) / 1e6, 3)

    render = one("render")
    core = one("core_input")
    # Asynchronous scheduling may finish an empty step for the preceding request.
    launch = min(s for s in by["launch"] if s[0] >= one("lookup")[1])
    (gpu,) = [s for s in by["device"] if s[:2] == launch[:2]]
    (block_hash,) = [s for s in by["hash"] if core[0] <= s[0] and s[1] <= core[1]]
    points = dict(
        build=built,
        receive=one("body")[1],
        parse=one("json")[1],
        validate=render[0],
        render=render[1],
        transfer=core[0],
        input=core[1],
        schedule=launch[0],
        execute=one("first_output")[1],
        return_text=first,
    )
    prev = start
    measured = {}
    for label, point in points.items():
        if point < prev:
            raise ValueError(f"Non-monotonic phase {label}")
        measured[label + "_ms"] = round((point - prev) / 1e6, 3)
        prev = point
    mode = "baseline"
    if paired:
        i = row["trial"]
        expected = "hit" if i == 1 or (i >= 2 and (i - 2) % 4 in (1, 2)) else "full"
        if len(by["hit"]) + len(by["full"]) != 1 or not by[expected]:
            raise ValueError(f"Unexpected trial mode at {i}, expected {expected}")
        if i == 1:
            one("verified")
        mode = ("check_" if i < 2 else "") + expected
    if row["blocks"] and (
        row["tokens"] != 2112 * row["blocks"] + 74
        or row["tokens"] - row["cached"] != 74
    ):
        raise ValueError("Unmatched token budget")
    return dict(
        mode=mode,
        **{
            k: v
            for k, v in row.items()
            if k not in ("start", "built", "first", "finish")
        },
        first_ms=round((first - start) / 1e6, 3),
        done_ms=round((finish - start) / 1e6, 3),
        **measured,
        segments_ms=duration(one("encode_chat_segments")),
        submit_ms=duration(one("submit")),
        hash_ms=duration(block_hash),
        lookup_ms=duration(one("lookup")),
        device_ms=gpu[2] / 1000,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--paired", action="store_true")
    args = parser.parse_args()
    with args.trace.open() as f:
        spans = sorted(
            (int(a), int(b), label, int(us)) for label, a, b, us in csv.reader(f)
        )
    rows = []
    for path in args.runs:
        with path.open() as f:
            for line in f:
                row = json.loads(line)
                i = bisect_left(spans, (row["start"],))
                j = bisect_left(spans, (row["first"],))
                rows.append(measure(row, spans[i:j], args.paired))
    for key, group in groupby(rows, lambda r: (r["case"], r["blocks"])):
        trials = [r["trial"] for r in group]
        minimum = 4 if args.paired else 2
        if trials != list(range(len(trials))) or len(trials) < minimum:
            raise ValueError(f"Missing or repeated trials in {key}")
        if args.paired and len(trials) % 2:
            raise ValueError(f"Unbalanced pairs in {key}")
    if not rows:
        raise ValueError("Empty run")
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    main()
