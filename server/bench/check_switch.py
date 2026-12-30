"""Audit the four synthetic history runs, including incorrect answers."""

import argparse
from collections import defaultdict
from itertools import product
import json
from pathlib import Path
from statistics import median

from bench.context_switch import evidence, verify

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/h20-switch.jsonl"
# filename, archived rectangle color, zero-based position, extra filler, concurrent arm
PLANS = {
    521: ("long", "blue", 1, 3200, False),
    522: ("longb", "red", 12, 3200, True),
    523: ("longc", "red", 1, 0, False),
    524: ("longd", "blue", 12, 0, True),
}
MODES = ("active", "cold", "prefix", "catchup")
PREAMBLE = ("old_prefix", "trigger", "active", "summary")


def read_rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def merge(folder):
    for seed, (name, color, position, delta, _) in PLANS.items():
        for part in [name] + (["receipt"] if seed == 522 else []):
            for row in read_rows(folder / f"switch-{part}.jsonl"):
                yield dict(
                    seed=seed, original=color, position=position, filler=delta, **row
                )


def check_warm(r):
    if not (r["ms"] > 0 and 0 <= r["cached"] <= r["prefix"]):
        raise ValueError("Invalid prefill measurement")


def check_answer(row, color):
    kind, mode, rep = row["kind"], row["mode"], row["rep"]
    price = (12010 if kind == "race" else 11730) + 13 * rep
    latest = ("red", "green")[rep % 2]
    if row["price"] != price or row["color"] != latest:
        raise ValueError("Wrong question")
    if row["correct"] is not verify(row["answer"], row["stop"], price, latest, color):
        raise ValueError("Wrong score")
    warm = mode in ("prefix", "catchup", "busy")
    if warm != bool(row["base"]) or (mode == "catchup") != bool(row.get("extra")):
        raise ValueError("Unexpected prefill path")
    if warm:
        check_warm(row["base"])
        if not 0 < row["arrival_ms"] < row["base"]["ms"]:
            raise ValueError("Missing in-flight arrival")
        if kind != "race" and row["during"] is not True:
            raise ValueError("Event arrived too late")
    if mode == "catchup":
        check_warm(row["extra"])
        if row["extra"]["prefix"] <= row["base"]["prefix"]:
            raise ValueError("Missing recent turns")


def validate(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["seed"]].append(row)
    if groups.keys() != PLANS.keys():
        raise ValueError("Unexpected seeds")
    for seed, group in groups.items():
        _, color, position, delta, race = PLANS[seed]
        if tuple(r["kind"] for r in group[:4]) != PREAMBLE:
            raise ValueError("Missing fixture")
        old, trigger, active, summary = group[:4]
        for record in group[:3]:
            check_warm(record)
        if not old["prefix"] <= 400000 < trigger["prefix"] < active["prefix"]:
            raise ValueError("Missing 400K crossing")
        if summary["missing"] != evidence(summary["text"]) or summary["stop"] != "stop":
            raise ValueError("Invalid summary diagnostics")
        cases = set(product(["trial"], MODES, range(6)))
        if race:
            cases.update(product(["race"], ["idle", "busy"], range(6)))
        if seed == 522:
            cases.update(product(["receipt"], ["catchup"], range(6)))
        for row in group:
            if (row["original"], row["position"], row["filler"]) != (
                color,
                position,
                delta,
            ):
                raise ValueError("Incorrect scenario")
        for row in group[3:]:
            if not (
                0 < row["first_ms"] <= row["done_ms"]
                and 0 <= row["cached"] <= row["tokens"]
                and row["generated"] > 0
            ):
                raise ValueError("Invalid stream measurement")
        for row in group[4:]:
            key = (row["kind"], row["mode"], row["rep"])
            if key not in cases:
                raise ValueError(f"Duplicate or unexpected case {seed} {key}")
            cases.remove(key)
            check_answer(row, color)
        if cases:
            raise ValueError(f"Missing cases {seed} {cases}")


def report(rows):
    groups = defaultdict(list)
    for row in rows:
        if "mode" in row:
            kind = row["kind"]
            label = str(row["filler"]) if kind == "trial" else kind
            groups[label, row["mode"]].append(row)
    print(
        "filler/group mode correct cached first_ms done_ms max_ms base_ms extra_ms correct_done_ms combined_ms"
    )
    for key, part in sorted(groups.items()):
        valid = [r for r in part if r["correct"]]
        print(
            *key,
            f"{len(valid)}/{len(part)}",
            *(
                round(median(r[k] for r in part), 2)
                for k in ("cached", "first_ms", "done_ms")
            ),
            max(r["done_ms"] for r in part),
            *(
                round(median(r[k]["ms"] for r in part), 2) if part[0].get(k) else "-"
                for k in ("base", "extra")
            ),
            round(median(r["done_ms"] for r in valid), 2) if valid else "-",
            round(
                median(
                    r["done_ms"]
                    + sum(r[k]["ms"] for k in ("base", "extra") if r.get(k))
                    for r in part
                ),
                2,
            )
            if key[0] != "race"
            else "-",
        )
    idle = {(r["seed"], r["rep"]): r["done_ms"] for r in groups["race", "idle"]}
    differences = [
        r["done_ms"] - idle[r["seed"], r["rep"]] for r in groups["race", "busy"]
    ]
    print(
        "busy - idle, ms (min/median/max)",
        *(round(f(differences), 2) for f in (min, median, max)),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--raw", type=Path, help="Merge five replay logs into JSONL on stdout"
    )
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    rows = list(merge(args.raw)) if args.raw else read_rows(args.archive)
    validate(rows)
    if args.raw:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False))
    else:
        report(rows)


if __name__ == "__main__":
    main()
