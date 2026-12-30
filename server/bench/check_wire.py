"""Offline audit of transport measurements. Does not load a screen or connect."""

import argparse
from collections import defaultdict
from itertools import product
import json
from pathlib import Path
from random import Random
from statistics import median

from bench.wire import PATHS, verdict
from bench.wire_interrupt import PLANS, WITH_OBSERVE
from bench.wire_lead import LEADS

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/mac-wire.jsonl"
GROUPS = {
    "health": ("keep", "fresh"),
    "frame": PATHS,
    "interrupt": PLANS,
    "lead": LEADS,
    "occupied": WITH_OBSERVE,
}


def check_observe(obs):
    if not (
        0 < obs["upload_sent_ms"] <= obs["registered_ms"] <= obs["ready_ms"]
        and obs["engine_ms"] > 0
    ):
        raise ValueError("Broken observation clock")


def check_image(r, arm):
    observed = arm.startswith(("ready", "early", "cut")) or (
        r["kind"] == "lead" and arm != "plain"
    )
    if observed != bool(r["obs"]) or not 0 < r["encode_ms"] <= r["start_ms"]:
        raise ValueError("Unexpected upload path")
    if r["quality"] != (int(arm[-2:]) if r["kind"] == "frame" else 75):
        raise ValueError("Wrong encoder quality")
    if observed:
        obs = r["obs"]
        check_observe(obs)
        if obs["upload_bytes"] <= r["jpeg_bytes"]:
            raise ValueError("Missing image bytes")
        if not r.get("resent") and r["start_ms"] < obs["registered_ms"]:
            raise ValueError("Referenced an unregistered frame")
        if arm.startswith(("ready", "cut")) and r["start_ms"] < obs["ready_ms"]:
            raise ValueError("Expected completed observation")
    inline = not observed or r.get("resent", False)
    if (r["chat_bytes"] > r["jpeg_bytes"]) != inline:
        raise ValueError("Unexpected inline image")
    if r["kind"] == "lead":
        if r["lead"] != LEADS[arm] or not r["lead"] <= r["wake_ms"] <= r["start_ms"]:
            raise ValueError("Wrong simulated speech-end time")
        if abs(r["user_ms"] + r["wake_ms"] - r["done_ms"]) > 0.002:
            raise ValueError("Wrong post-speech duration")


def check_interrupt(r):
    if not (
        0 <= r["cancel_sent_ms"] <= r["ack_ms"]
        and r["old_end_ms"] > 0
        and 0 <= r["ignored"] < r["fragments"]
    ):
        raise ValueError("Invalid interrupt timeline")
    if r["state"] not in ("cancelled", "finished") or (
        not r["old_done"] and r["state"] != "cancelled"
    ):
        raise ValueError("Unknown old-stream outcome")
    if (r["status"], r["ack_state"]) not in (
        (202, "cancel_requested"),
        (200, "cancelled"),
        (200, "finished"),
    ):
        raise ValueError("Invalid cancellation acknowledgment")
    if r["kind"] == "occupied":
        obs = r["background"]
        check_observe(obs)
        if not obs["upload_sent_ms"] < r["before_ms"] < obs["registered_ms"]:
            raise ValueError("Observation not in flight")


def validate(rows):
    pending = set()
    for group, arms in GROUPS.items():
        pending.update(product([group], range(12 if group == "health" else 8), arms))
    result = defaultdict(list)
    for r in rows:
        k = r["kind"]
        i = r.get("case", r.get("rep"))
        arm = r.get("plan", r.get("arm", r.get("mode")))
        key = (k, i, arm)
        if key not in pending:
            raise ValueError(f"Unknown or repeated measurement {key}")
        pending.remove(key)
        result[k, arm].append(r)
        if k == "health":
            if r["ms"] <= 0:
                raise ValueError("Invalid health timing")
            continue
        right = (i // 2 + i) % 2
        code = str(Random(1654 + i).randrange(1000, 10000))
        if (r["right"], r["code"]) != (right, code):
            raise ValueError("Wrong screen")
        score = verdict(r["answer"], r["stop"], right, code)
        if any(r[f] != v for f, v in score.items()):
            raise ValueError("Incorrect score")
        if not (
            0 <= r["cached"] <= r["tokens"]
            and 0 <= r["start_ms"] <= r["sent_ms"] <= r["first_ms"] <= r["done_ms"]
        ):
            raise ValueError("Invalid response measurement")
        if k in ("frame", "lead"):
            check_image(r, arm)
        else:
            check_interrupt(r)
    if pending:
        raise ValueError(f"Missing data {len(pending)}")
    return result


def report(groups):
    for k, arms in GROUPS.items():
        for arm in arms:
            rs = groups[k, arm]
            if k == "health":
                print(k, arm, "ms", median(r["ms"] for r in rs))
                continue
            time = "user_ms" if k == "lead" else "done_ms"
            print(
                k,
                arm,
                len(rs),
                "correct",
                sum(r["digits"] and r["button"] == "correct" for r in rs),
                "median",
                round(median(r[time] for r in rs), 2),
                "max",
                max(r[time] for r in rs),
                end=" ",
            )
            if k in ("frame", "lead"):
                sizes = [
                    r["chat_bytes"] + (r["obs"] or {}).get("upload_bytes", 0)
                    for r in rs
                ]
                print(
                    "bytes",
                    median(sizes),
                    "opened",
                    sum(r["chat_new"] for r in rs),
                    "chat_ms",
                    round(median(r["chat_ms"] for r in rs), 2),
                )
            else:
                print(
                    "cancelled",
                    sum(r["state"] == "cancelled" for r in rs),
                    "ack_ms",
                    round(median(r["ack_ms"] for r in rs), 2),
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    report(
        validate([json.loads(line) for line in args.archive.read_text().splitlines()])
    )
