"""Offline scoring for synthetic card selection. No prompts contain the key."""

import argparse
import json
from pathlib import Path

from bench.delegate_targets import (
    ARCHIVE,
    CALLER,
    NORMAL,
    requests,
    SWAPPED,
    VARIANTS,
    View,
    fixture,
    prompt,
)
from bench.qwen_writing import MODEL

NEEDS_DETAIL = (1, 2, 4, 15, 16)


def expected(variant):
    if variant == "contrast":
        return [["cancel", *SWAPPED[1]]]
    if variant == "unclear":
        return [["ask"]]
    labels = SWAPPED if variant == "swapped" else NORMAL
    versions = dict(labels)
    answers = [
        ["query", *labels[1]],
        ["update", *labels[0]],
        ["ask"],
        ["cancel", *labels[2]],
        ["query", *labels[4]],
        ["ask"],
        ["none"],
        ["cancel", "D72", versions["D72"]],
        ["none"],
        ["query", "D46", versions["D46"]],
        ["missing"],
        ["query", *labels[4]],
        ["list"],
        ["update", "D19", versions["D19"]],
        ["update", *labels[3]],
        ["cancel", *labels[1]],
    ]
    if variant == "titles":
        for n in NEEDS_DETAIL:
            answers[n - 1] = ["ask"]
    return answers


def evaluate(root, variant):
    d = root / variant
    if (d / "prompt.txt").read_text() != prompt(variant):
        raise ValueError("Prompt mismatch")
    metrics = json.loads((d / "metrics.json").read_text())
    if not (
        metrics["model"] == MODEL
        and metrics["echoed_effort"] == "xhigh"
        and metrics["deltas"] > 0
        and metrics["sent_ms"]
        < metrics["provider_first_ms"]
        <= metrics["first_ms"]
        <= metrics["done_ms"]
        and metrics["input_tokens"] > 0
        and 0 <= metrics["reasoning_tokens"] < metrics["output_tokens"]
    ):
        raise ValueError("Unexpected provider receipt")
    replies = json.loads((d / "answer.txt").read_text())
    if not isinstance(replies, list) or len(replies) != len(requests(variant)):
        raise ValueError("Wrong number of replies")
    rows = []
    for i, (reply, key) in enumerate(zip(replies, expected(variant), strict=True), 1):
        # Every row gets a fresh set of cards. The answer key never grants access.
        slots, grants, cards = fixture(variant)
        result = View(slots, CALLER, grants).replay(reply)
        changed = [
            r.task
            for r in cards
            if slots.active[r].state != "running"
            or slots.latest[r.session, r.task] != r
        ]
        correct = reply == key and result != "reject"
        intended = [key[1]] if key[0] in ("cancel", "update") else []
        if correct and (
            changed != intended
            or result
            != {"cancel": "cancelling", "update": "updated", "query": "running"}.get(
                key[0], key[0]
            )
        ):
            raise ValueError("Unexpected simulation result")
        rows.append(
            dict(
                index=i,
                reply=reply,
                key=key,
                result=result,
                correct=correct,
                changes=changed,
                wrong_change=bool(changed and not correct),
            )
        )
    return rows, metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    for variant in VARIANTS:
        rows, metrics = evaluate(args.archive, variant)
        print(
            variant,
            "correct",
            sum(row["correct"] for row in rows),
            "questions",
            sum(row["result"] == "ask" for row in rows),
            "wrong changes",
            sum(row["wrong_change"] for row in rows),
            "ms",
            metrics["done_ms"],
        )
        for row in rows:
            if not row["correct"]:
                print(row)


if __name__ == "__main__":
    main()
