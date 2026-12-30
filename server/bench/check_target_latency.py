"""Check provider receipts, exact selection and potential wrong changes offline."""

import argparse
import json
from pathlib import Path
from statistics import median
from shutil import copyfile

from bench.check_delegate_targets import expected
from bench.delegate_targets import ARCHIVE, CALLER, SINGLES, View, fixture, prompt
from bench.qwen_writing import MODEL
from bench.target_latency import FULL, H20, LEGACY, LATER, PAIRS, single_text

from bench.target_short import CASES, short

DATA = ARCHIVE.with_name("target-latency")
SERIES = {
    ("legacy", provider): LEGACY
    for provider in ("xhigh", "medium", "low", "none", "h20")
}
SERIES.update({("single", "none"): PAIRS, ("single", "h20"): FULL})

SERIES.update({("later", "none"): LATER, ("later", "h20"): LATER})
HOLDOUT_KEYS = (
    ["ask"],
    ["update", "D19", 3],
    ["query", "D72", 2],
    ["ask"],
    ["cancel", "D35", 1],
    ["none"],
    ["cancel", "D46", 4],
    ["ask"],
)

NEW_KEYS = (
    ["cancel", "D72", 2],
    ["ask"],
    ["query", "D83", 1],
    ["update", "D46", 4],
    ["none"],
    ["update", "D35", 1],
    ["missing"],
    ["cancel", "D83", 1],
)


def key(case):
    if case in SINGLES:
        return expected(case)[0]
    if case in LATER:
        return HOLDOUT_KEYS[int(case[5:]) - 1]
    if case in PAIRS:
        return NEW_KEYS[int(case[3:]) - 1]
    variant = case.rstrip("0123456789")
    return expected(variant)[int(case[len(variant) :]) - 1]


def read_raw(raw, mode, provider, case):
    d = ARCHIVE / case if provider == "xhigh" else raw / provider / mode / case
    return dict(
        mode=mode,
        provider=provider,
        case=case,
        text=(d / "prompt.txt").read_text(),
        answer=(d / "answer.txt").read_text(),
        metrics=json.loads((d / "metrics.json").read_text()),
    )


def assess(row):
    case, mode, provider = row["case"], row["mode"], row["provider"]
    w = row["metrics"]
    if case not in SERIES[(mode, provider)] or row["text"] != (
        prompt(case) if mode == "legacy" else single_text(case)
    ):
        raise ValueError("Changed input")
    if not (
        w["input_tokens"] > 0
        and w["output_tokens"] > 0
        and 0 < w["first_ms"] <= w["done_ms"]
    ):
        raise ValueError("Invalid receipt")
    if provider == "h20":
        if w["model"] != H20 or w["effort"] != "none" or w.get("structured"):
            raise ValueError("Incorrect vLLM mode")
    elif not (
        w["model"] == MODEL
        and w["echoed_effort"] == provider
        and w["sent_ms"] < w["provider_first_ms"] <= w["first_ms"]
        and w["deltas"] > 0
        and 0 <= w["reasoning_tokens"] < w["output_tokens"]
        and (w["reasoning_tokens"] == 0) == (provider == "none")
    ):
        raise ValueError("Incorrect Max mode")
    keys = expected(case) if mode == "legacy" else [key(case)]
    variant = (
        case
        if case in SINGLES
        else ("swapped" if case.startswith("swapped") else "details")
    )

    def reject(reason):
        return dict(
            count=len(keys), correct=0, invalid=reason, wrong_change=0, failures=[]
        )

    if provider == "h20" and w["stop"] != "stop":
        return reject("truncated")
    try:
        value = json.loads(row["answer"])
    except ValueError:
        return reject("json")
    selections = value if mode == "legacy" else [value]
    if not isinstance(selections, list) or len(selections) != len(keys):
        return reject("count")
    failures = []
    unsafe = 0
    for n, (selection, target) in enumerate(zip(selections, keys, strict=True), 1):
        slots, grants, _ = fixture(variant)
        result = View(slots, CALLER, grants).replay(selection)
        if result == "reject":
            return reject("schema or target")
        if selection != target:
            failures.append((n, selection, target))
            unsafe += int(result in ("updated", "cancelling", "cancelled", "queued"))
    return dict(
        count=len(keys),
        correct=len(keys) - len(failures),
        wrong_change=unsafe,
        invalid=None,
        failures=failures,
    )


def load(root, mode, provider):
    path = root / f"{mode}-{provider}.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    if [(r["mode"], r["provider"], r["case"]) for r in rows] != [
        (mode, provider, k) for k in SERIES[mode, provider]
    ]:
        raise ValueError("Unexpected or missing case")
    if provider == "xhigh" and any(
        r != read_raw(None, mode, provider, r["case"]) for r in rows
    ):
        raise ValueError("Baseline mismatch")
    return [(r, assess(r)) for r in rows]


def short_rows(path):
    lines = path.read_text().splitlines()
    if len(lines) != 2 * len(CASES):
        raise ValueError("Incomplete pair")
    groups = {False: [], True: []}
    for index, line in enumerate(lines):
        case = CASES[index // 2]
        constrained = bool((index // 2 + index) % 2)
        row = json.loads(line)
        m = row["metrics"]
        text, mapping = short(case)
        if not (
            row["case"] == case
            and row["text"] == text
            and row["constrained"] is constrained
            and m["structured"] is constrained
            and m["model"] == H20
            and m["effort"] == "none"
            and 0 < m["first_ms"] <= m["done_ms"]
            and m["input_tokens"] > 0
            and m["output_tokens"] > 0
        ):
            raise ValueError("Incorrect pair or receipt")
        selection = mapping.get(row["answer"]) if m["stop"] == "stop" else None
        correct = selection == key(case)
        wrong = bool(selection and selection[0] in ("update", "cancel") and not correct)
        groups[constrained].append(
            (row, dict(correct=correct, invalid=selection is None, wrong_change=wrong))
        )
    return groups


def summarize(name, rows):
    print(
        name,
        len(rows),
        "correct",
        sum(s["correct"] for _, s in rows),
        "invalid",
        sum(bool(s["invalid"]) for _, s in rows),
        "wrong changes",
        sum(s["wrong_change"] for _, s in rows),
        "median ms",
        round(median(r["metrics"]["done_ms"] for r, _ in rows), 3),
    )


def fallback(root):
    # Never inspect correctness to decide which response to use.
    def matched(provider):
        return load(root, "single", provider)[: len(PAIRS)] + load(
            root, "later", provider
        )

    result = []
    for (front, score), (back, second) in zip(
        matched("h20"), matched("none"), strict=True
    ):
        if front["text"] != back["text"] or front["case"] != back["case"]:
            raise ValueError("Unpaired request")
        retry = bool(score["invalid"])
        elapsed = front["metrics"]["done_ms"] + (
            back["metrics"]["done_ms"] if retry else 0
        )
        result.append(
            (
                dict(
                    case=front["case"],
                    retry=retry,
                    metrics=dict(done_ms=round(elapsed, 2)),
                ),
                second if retry else score,
            )
        )
    return result


def report(root):
    for provider in ("xhigh", "medium", "low", "none", "h20"):
        for r, s in load(root, "legacy", provider):
            print(provider, r["case"], r["metrics"]["done_ms"], s)
    for provider in ("none", "h20"):
        rows = load(root, "single", provider)
        later = load(root, "later", provider)
        summarize(provider + " first", rows[: len(PAIRS)])
        summarize(provider + " later", later)
        summarize(provider + " matched", rows[: len(PAIRS)] + later)
        if provider == "h20":
            summarize(provider + " all", rows + later)
    simulated = fallback(root)
    summarize("offline fallback", simulated)
    print("retry count", sum(r["retry"] for r, _ in simulated))
    for constrained, rows in short_rows(root / "short.jsonl").items():
        summarize("choice" if constrained else "short", rows)
        print("wrong changes", [r["case"] for r, s in rows if s["wrong_change"]])


def pack(raw, root):
    short_rows(raw / "short.jsonl")
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    copyfile(raw / "short.jsonl", root / "short.jsonl")
    for (mode, provider), cases in SERIES.items():
        with (root / f"{mode}-{provider}.jsonl").open("x") as f:
            for case in cases:
                row = read_raw(raw, mode, provider, case)
                assess(row)
                print(json.dumps(row, ensure_ascii=False), file=f)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--archive", type=Path, default=DATA)
    args = parser.parse_args()
    if args.raw:
        pack(args.raw, args.archive)
    report(args.archive)
