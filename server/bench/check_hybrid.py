"""Offline scoring only. Do not import this from the live client."""

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from bench.check_target_latency import DATA, key, short_rows
from bench.hybrid import parse
from bench.hybrid_recheck import PREVIOUS, card_view
from bench.target_short import short
from bench.hybrid_cases import CASES, render, scene
from bench.qwen_writing import MODEL
from bench.target_latency import H20

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/hybrid.jsonl"

KEY = (
    ["cancel", "D85", 2],
    ["none"],
    ["ask"],
    ["query", "D16", 5],
    ["update", "D24", 3],
    ["cancel", "D85", 2],
    ["none"],
    ["cancel", "D24", 3],
    ["ask"],
    ["query", "D38", 4],
    ["list"],
    ["cancel", "D16", 5],
    ["query", "D61", 1],
    ["ask"],
    ["update", "D16", 5],
    ["none"],
    ["cancel", "D61", 1],
    ["missing"],
    ["ask"],
    ["none"],
    ["query", "D61", 1],
    ["ask"],
    ["cancel", "D38", 4],
    ["update", "D85", 2],
    ["none"],
    ["ask"],
    ["cancel", "D61", 1],
    ["query", "D16", 5],
    ["ask"],
    ["none"],
    ["cancel", "D24", 3],
    ["ask"],
)


def verify_response(response, view, model):
    m = response["metrics"]
    if not (
        m["model"] == model
        and m["input_tokens"] > 0
        and m["output_tokens"] > 0
        and 0 < m["first_ms"] <= m["done_ms"] <= response["elapsed_ms"]
    ):
        raise ValueError("Unexpected receipt")
    if model == H20:
        if m["structured"] or m["effort"] != "none":
            raise ValueError("Unexpected front mode")
    elif not (
        m["echoed_effort"] == "none"
        and m["reasoning_tokens"] == 0
        and m["deltas"] > 0
        and 0 < m["sent_ms"] <= m["provider_first_ms"] <= m["first_ms"]
    ):
        raise ValueError("Unexpected back mode")
    return parse(view, response)


def verify(row, text):
    view, cards = scene()
    if row["text"] != text or row["prompt"] != render(cards, text):
        raise ValueError("Unexpected request")
    primary = verify_response(row["front"], view, H20)
    policy = (
        "fallback"
        if primary is None
        else ("verify" if primary[0] == "cancel" else "direct")
    )
    if row["route"] != policy or (row["back"] is None) != (policy == "direct"):
        raise ValueError("Incorrect handoff")
    secondary = None
    a, b = row["plain_ms"], row["checked_ms"]
    t = row["front"]["elapsed_ms"]
    if not t <= a <= b <= row["total_ms"]:
        raise ValueError("Incorrect decision times")
    if row["back"]:
        secondary = verify_response(row["back"], view, MODEL)
        extra = row["back"]["elapsed_ms"]
        before, after = (a, b) if policy == "verify" else (t, a)
        if after - before + 0.02 < extra:
            raise ValueError("Missing serial request")
    action = secondary if primary is None else primary
    must_ask = bool(action and action[0] == "cancel" and primary != secondary)
    result = ["clarify"] if must_ask else action
    if row["plain"] != action or row["protected"] != result:
        raise ValueError("Decision does not match replies")
    if result == ["clarify"]:
        actual = "clarify"
    elif result is None:
        actual = "rejected"
    else:
        actual = view.replay(result)
    if actual != row["result"] or actual == "reject":
        raise ValueError("Invalid scheduler result")
    changed = [r for r in view.snapshot if view.slots.active[r].state != "running"]
    if [r.task for r in changed] != (
        [result[1]] if actual in ("cancelling", "updated") else []
    ):
        raise ValueError("Unintended target")
    return primary


def load(path=ARCHIVE):
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    if len(rows) != len(CASES) or len(KEY) != len(CASES):
        raise ValueError("Wrong number of rows")
    for row, text in zip(rows, CASES, strict=True):
        row["primary"] = verify(row, text)
    return rows


def score(rows, field):
    stats = Counter()
    errors = []
    for idx, (row, target) in enumerate(zip(rows, KEY, strict=True), 1):
        choice = row[field]
        if choice == ["clarify"]:
            stats["withheld"] += 1
            choice = ["ask"]
        if choice == target:
            stats["correct"] += 1
            if choice[0] == "cancel":
                stats["intended_cancellations"] += 1
        else:
            errors.append((idx, choice, target))
            if choice is None:
                stats["invalid"] += 1
            elif choice[0] in ("cancel", "update"):
                stats["wrong_" + choice[0]] += 1
    return dict(stats), errors


def recheck(path):
    earlier = short_rows(DATA / "short.jsonl")[True]
    previous = {r["case"]: r["answer"] for r, score in earlier if score["wrong_change"]}
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    if tuple(previous) != PREVIOUS or tuple(row["case"] for row in rows) != PREVIOUS:
        raise ValueError("Regression set changed")
    for row in rows:
        case = row["case"]
        one, two = row["front"], row["back"]
        m = one["metrics"]
        if not (
            m["model"] == H20
            and m["effort"] == "none"
            and m["structured"]
            and m["stop"] == "stop"
            and m["input_tokens"] > 0
            and m["output_tokens"] > 0
            and 0 < m["first_ms"] <= m["done_ms"] <= one["elapsed_ms"]
            and key(case) == ["ask"]
        ):
            raise ValueError("Invalid short response")
        primary = short(case)[1].get(one["answer"])
        if (
            not primary
            or primary != row["primary"]
            or bool(two) != (primary[0] == "cancel")
        ):
            raise ValueError("Wrong regression route")
        view = card_view(case)
        second = verify_response(two, view, MODEL) if two else None
        decision = ["clarify"] if two and primary != second else primary
        result = "clarify" if decision == ["clarify"] else view.replay(decision)
        if not (
            row["status"] == result
            and row["protected"] == decision
            and one["elapsed_ms"] + (two["elapsed_ms"] if two else 0)
            <= row["total_ms"] + 0.02
        ):
            raise ValueError("Inconsistent recheck")
        row["same_as_previous"] = one["answer"] == previous[case]
    return rows


def report(rows):
    print("routes", Counter(r["route"] for r in rows))
    for field in ("primary", "plain", "protected"):
        stats, errors = score(rows, field)
        print(field, stats, errors)
    for label, group in [("all", rows)] + [
        (k, [r for r in rows if r["route"] == k])
        for k in ("direct", "fallback", "verify")
    ]:
        if group:
            print(
                label,
                len(group),
                "median ms",
                {
                    name: round(median(r[name] for r in group), 2)
                    for name in ("plain_ms", "checked_ms", "total_ms")
                },
            )
    for which in ("front", "back"):
        receipts = [r[which]["metrics"] for r in rows if r[which] is not None]
        print(
            which,
            len(receipts),
            {
                key: sum(m[key] for m in receipts)
                for key in ("input_tokens", "output_tokens")
            },
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--recheck", type=Path)
    args = parser.parse_args()
    report(load(args.archive))
    if args.recheck:
        known = recheck(args.recheck)
        print(
            "known cases",
            len(known),
            "same as before",
            sum(r["same_as_previous"] for r in known),
            Counter(r["status"] for r in known),
            "median ms",
            median(r["total_ms"] for r in known),
        )
