"""Validate counts, branch integrity and timing in the compact-prefill replay."""

import argparse
from collections import Counter
from itertools import product
from pathlib import Path
from statistics import median

from bench.check_switch import check_warm, read_rows
from bench.context_switch import verify
from bench.prefill_yield import POLICIES, fixture, new_block

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/h20-yield.jsonl"
SEEDS = (522, 524)


def check_path(r, policy):
    f = r["front"]
    for answer in (f, r["after"]):
        if not (
            0 < answer["first_ms"] <= answer["done_ms"]
            and 0 <= answer["cached"] <= answer["tokens"]
        ):
            raise ValueError("Invalid response timing or cache count")
    if f["elapsed_ms"] < f["done_ms"] or f["inflight"] != (policy != "idle"):
        raise ValueError("Missing foreground overlap")
    steps = f["steps"]
    if policy == "idle":
        if steps or f["arrival_ms"] is not None:
            raise ValueError("Contaminated idle control")
    elif not steps or not (r["delay"] <= f["arrival_ms"] < r["delay"] + 50):
        raise ValueError("Invalid interruption time")
    if len(steps) > (4 if policy in ("both", "slice") else 1):
        raise ValueError("Unexpected number of prefill requests")
    if policy in ("cancel", "both"):
        if (
            not f["cancel"]
            or f["cancel"]["state"] != "cancelled"
            or steps[-1]["prefix"] is not None
        ):
            raise ValueError("Cancellation not confirmed")
        steps = steps[:-1]
    elif f["cancel"]:
        raise ValueError("Unexpected DELETE")
    for step in steps:
        check_warm(step)
    if bool(r["redo"]) == f["ready"] or f["ready"] != (policy == "whole"):
        raise ValueError("Incorrect resume path")
    base = r["redo"] or steps[-1]
    check_warm(base)
    if new_block(base["prefix"], r["added"]) != bool(r["extra"]):
        raise ValueError("Bad catch-up decision")
    end = base["prefix"] + r["added"]
    if r["extra"]:
        check_warm(r["extra"])
        if r["extra"]["prefix"] != end:
            raise ValueError("Lost appended record")
    if r["after"]["tokens"] != end + 1021:
        raise ValueError("Incorrect final prompt length")


def validate(rows):
    cases = set(product(["pair"], SEEDS, range(6), POLICIES))
    cases.update(product(["continued"], SEEDS, range(6), ["slice"]))
    cases.add(("repair", 522, 3, "whole"))
    sources = Counter()
    for r in rows:
        seed, kind = r["seed"], r["kind"]
        if kind == "source":
            check_warm(r)
            if r["prefix"] != 410798 or r["original"] != fixture(seed)["original"]:
                raise ValueError("Unexpected old history")
            sources[seed] += 1
            continue
        p, rep = r.get("policy", "slice"), r["rep"]
        case = (kind, seed, rep, p)
        if case not in cases:
            raise ValueError(f"Duplicate or unexpected case {case}")
        cases.remove(case)
        if (
            r["delay"] != (50, 350)[rep % 2]
            or r["added"] != (66, 3266)[(rep // 2 + seed // 2) % 2]
        ):
            raise ValueError("Wrong delay or appendix")
        check_path(r, p)
        f, a = r["front"], r["after"]
        original = fixture(seed)["original"]
        color = r["color"]
        if kind == "continued":
            target = ("D8", "F6")[rep % 2]
            if (
                target not in r["correction"]
                or f["answer"] != "hold"
                or f["stop"] != "stop"
            ):
                raise ValueError("No confirmed pause before switching")
            expected = f"FD-C85F48|100|11300|{12210 + 13 * rep}|{target}|hold|{original}|{color}"
            correct = a["answer"] == expected and a["stop"] == "stop"
        else:
            if f["correct"] is not verify(
                f["answer"], f["stop"], 12010 + 13 * rep, color, original
            ):
                raise ValueError("Wrong foreground score")
            correct = verify(a["answer"], a["stop"], 11730 + 13 * rep, color, original)
        if a["correct"] is not correct:
            raise ValueError("Wrong candidate score")
    if cases or sources != Counter({522: 2, 524: 2}):
        raise ValueError("Incomplete runs")


def report(rows):
    pairs = {(r["seed"], r["rep"], r["policy"]): r for r in rows if r["kind"] == "pair"}
    print(
        "delay policy n front_ok after_ok first_ms elapsed_ms max_ms vs_idle_ms vs_whole_ms resume_ms"
    )
    for delay in (50, 350, None):
        for p in POLICIES:
            group = [
                r
                for r in pairs.values()
                if r["policy"] == p and (not delay or r["delay"] == delay)
            ]

            def differences(other):
                return [
                    r["front"]["elapsed_ms"]
                    - pairs[r["seed"], r["rep"], other]["front"]["elapsed_ms"]
                    for r in group
                ]

            front = [r["front"] for r in group]
            print(
                delay or "all",
                p,
                len(group),
                sum(f["correct"] for f in front),
                sum(r["after"]["correct"] for r in group),
                *(
                    round(median(f[k] for f in front), 2)
                    for k in ("first_ms", "elapsed_ms")
                ),
                max(f["elapsed_ms"] for f in front),
                *(round(median(differences(k)), 2) for k in ("idle", "whole")),
                round(median(r["redo"]["ms"] if r["redo"] else 0 for r in group), 2),
            )
    for kind in ("continued", "repair"):
        answers = [r["after"] for r in rows if r["kind"] == kind]
        print(kind, sum(a["correct"] for a in answers), "/", len(answers))
    for r in rows:
        if "after" in r and not r["after"]["correct"]:
            print(
                "Failed",
                r["seed"],
                r["rep"],
                r.get("policy", "slice"),
                r["after"]["answer"],
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    data = read_rows(parser.parse_args().archive)
    validate(data)
    report(data)
