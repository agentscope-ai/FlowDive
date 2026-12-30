"""Validate repeated-interruption sessions and derive paired latency summaries."""

from argparse import ArgumentParser
from collections import Counter
from itertools import product
from pathlib import Path
from statistics import median

from bench.check_switch import check_warm, read_rows
from bench.resume_prefill import BLOCK, LENGTH, PLANS, Rebuild

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/h20-resume.jsonl"
COLORS = {522: "red", 524: "blue"}


def check_response(r):
    if not (
        0 < r["first_ms"] <= r["done_ms"]
        and 0 <= r["cached"] <= r["tokens"]
        and r["generated"] > 0
    ):
        raise ValueError("Bad response counters")


def check_case(r):
    seed, rep, plan = r["seed"], r["rep"], r["policy"]
    steps = r["steps"]
    if r["blocked"] or len(r["fronts"]) != 3:
        raise ValueError("Incomplete continuation")
    if (plan == "idle") != (not steps) or bool(r["idle_pre"]) != (plan == "idle"):
        raise ValueError("Wrong idle control")
    for i, f in enumerate(r["fronts"]):
        check_response(f)
        if f["stop"] != "stop" or f["answer"] != "hold":
            raise ValueError("No confirmed pause")
        if i and f["tokens"] <= r["fronts"][i - 1]["tokens"]:
            raise ValueError("Missing correction")
        if plan == "idle":
            if f["arrival_ms"] is not None:
                raise ValueError("Incorrect reference timing")
        elif i >= len(steps) or not (
            50 + 50 * (rep % 2) <= f["arrival_ms"] < steps[i]["ms"]
        ):
            raise ValueError("Missed in-flight interruption")
    if steps:
        rebuild = Rebuild([None] * 13, plan)
        for step in steps:
            check_warm(step)
            expected = rebuild.next_step()
            if not expected or expected[1:] != (step["offset"], step["blocks"]):
                raise ValueError("Unexpected text prefix or stale cursor")
            rebuild.record(expected, {k: step[k] for k in ("prefix", "cached", "ms")})
        if rebuild.next_step() or rebuild.offset != LENGTH:
            raise ValueError("Truncated history")
        base = steps[-1]
    else:
        base = r["idle_pre"]
        check_warm(base)
    after = r["after"]
    check_response(after)
    if r["resume_ms"] <= 0 or after["tokens"] - base["prefix"] != 1166:
        raise ValueError("Incomplete post-switch prompt")
    price = 12120 + 13 * rep
    cell = ("D8", "F6")[rep % 2]
    latest = ("red", "green")[rep % 2]
    answer = f"FD-C85F48|11300|{price}|{cell}|hold|{COLORS[seed]}|{latest}|松树|月亮"
    if r["correct"] is not (after["stop"] == "stop" and answer == after["answer"]):
        raise ValueError("Incorrect score")


def validate(rows, seeds=tuple(COLORS)):
    expected = set(product(seeds, range(4), PLANS))
    meta = set(product(seeds, ("source", "active")))
    cases = {}
    for r in rows:
        key = (r["seed"], r["kind"])
        if key in meta:
            check_warm(r)
            if r["prefix"] != {"source": 410798, "active": 440835}[r["kind"]]:
                raise ValueError("Unexpected source history")
            meta.remove(key)
            continue
        key = (r["seed"], r.get("rep"), r.get("policy"))
        if r["kind"] != "case" or key not in expected:
            raise ValueError(f"Unknown or duplicate trial {key}")
        check_case(r)
        cases[key] = r
        expected.remove(key)
    if meta or expected:
        raise ValueError("Missing run or trial")
    return cases


def report(cases):
    print(
        "policy n correct front1 front2 front3 max_front2 diff2_vs_idle after3_idle_ms prefill_ms after_ms"
    )
    for p in PLANS:
        group = [r for r in cases.values() if r["policy"] == p]
        delta = [
            r["fronts"][1]["done_ms"]
            - cases[r["seed"], r["rep"], "idle"]["fronts"][1]["done_ms"]
            for r in group
        ]
        totals = [sum(s["ms"] for s in r["steps"] or [r["idle_pre"]]) for r in group]
        print(
            p,
            len(group),
            sum(r["correct"] for r in group),
            *(
                round(median(r["fronts"][i]["done_ms"] for r in group), 2)
                for i in range(3)
            ),
            round(max(r["fronts"][1]["done_ms"] for r in group), 2),
            round(median(delta), 2),
            round(median(r["resume_ms"] for r in group), 2),
            round(median(totals), 2),
            round(median(r["after"]["done_ms"] for r in group), 2),
        )
        text = [
            (s, t)
            for r in group
            for s, t in zip(r["steps"], r["steps"][1:])
            if 0 < s["offset"] < LENGTH
        ]
        hits = sum(b["cached"] == a["prefix"] // BLOCK * BLOCK for a, b in text)
        if text:
            choices = Counter(
                s["blocks"] for r in group for s in r["steps"] if s["blocks"]
            )
            print(
                "  complete-block hits after partial text",
                hits,
                "/",
                len(text),
                "requested blocks",
                dict(choices),
            )
        for r in group:
            if not r["correct"]:
                print("  failed", r["seed"], r["rep"], r["after"]["answer"])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    report(validate(read_rows(args.archive)))
