"""Offline checks for complete chains, click dependencies, image versions and latency."""

import argparse
from collections import defaultdict
from itertools import product
import json
from pathlib import Path
from statistics import median

from bench.overlap import judge
from bench.pipeline import MODES, ORDERS
from bench.pipeline_guard import GUARDS

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/mac-pipeline.jsonl"


def read(path=ARCHIVE):
    return [json.loads(line) for line in path.read_text().splitlines()]


def check_reply(r):
    if not (
        0
        <= r["sent_ms"]
        <= r["first_ms"]
        <= r["last_ms"]
        <= r["finish_ms"]
        <= r["done_ms"]
    ):
        raise ValueError("Out-of-order SSE timestamps")
    if not (0 <= r["cached"] <= r["tokens"] and r["size"] > 0):
        raise ValueError("Invalid counters")


def check_chain(chain):
    kind, mode, rep = chain["scene"], chain["mode"], chain["rep"]
    steps = chain["steps"]
    if not 1 <= len(steps) <= 4:
        raise ValueError("Unexpected chain length")
    gate = 0 if kind == "instant" else 250
    previous = None
    for i, s in enumerate(steps):
        r = s["reply"]
        check_reply(r)
        if s["index"] != i or s["blue"] != ORDERS[rep][i]:
            raise ValueError("Unexpected target")
        if (
            s["click_ms"] < max(gate, r["done_ms"])
            or not s["click_ms"] <= s["confirm_ms"] <= s["release_ms"]
        ):
            raise ValueError("Unconfirmed action")
        if s["repeated"] != "stale":
            raise ValueError("Duplicate action accepted")
        if previous:
            if not previous["correct"] or r["tokens"] <= previous["reply"]["tokens"]:
                raise ValueError("Missing causal predecessor")
            if (
                s["gap_ms"] is None
                or s["gap_ms"] + 0.01
                < previous["release_ms"] - previous["click_ms"] + s["click_ms"]
            ):
                raise ValueError("Next action preceded verification")
        elif s["gap_ms"] is not None:
            raise ValueError("Unexpected first interval")
        invalid = kind == "swap" and i in (1, 3) and mode != "direct"
        if s["invalid"] != invalid or bool(s["stale"]) != (
            invalid and mode in ("predict", "replace")
        ):
            raise ValueError("Mismatched frame version")
        if s["stale"]:
            check_reply(s["stale"])
            if not (s["stale"]["sent_ms"] < 100 <= r["sent_ms"] and r["inline"]):
                raise ValueError("Missing new-frame inference")
        obs = s["observation"]
        if bool(obs) != (mode in ("register", "vision", "image")):
            raise ValueError("Wrong observation path")
        if obs and not 0 < obs["reg_ms"] <= obs["done_ms"]:
            raise ValueError("Late registration")
        if not r["inline"] and (not obs or r["sent_ms"] < obs["reg_ms"] or invalid):
            raise ValueError("Invalid image reference")
        if (
            r["stop"] != "stop"
            or judge(r["answer"], r["stop"], s["actual"]) != "correct"
        ):
            raise ValueError("Unexpected dispatch target")
        if s["correct"] is not (s["verified"] and s["actual"] == s["blue"]):
            raise ValueError("Incorrect action score")
        previous = s
    success = len(steps) == 4 and all(s["correct"] for s in steps)
    elapsed = (
        steps[0]["click_ms"]
        + sum(s["gap_ms"] for s in steps[1:])
        + steps[-1]["release_ms"]
        - steps[-1]["click_ms"]
    )
    if (
        chain["ok"] != success
        or (not success and steps[-1]["correct"])
        or chain["total_ms"] + 0.01 < elapsed
    ):
        raise ValueError("Wrong chain score or duration")


def validate(rows):
    pending = set()
    for kind, modes in MODES.items():
        pending.update(product(range(len(ORDERS)), [kind], modes))
    seen = set()
    groups = defaultdict(list)
    for r in rows:
        key = r["rep"], r["scene"], r["mode"]
        if r["kind"] != "chain" or key not in pending or r["nonce"] in seen:
            raise ValueError("Duplicate or unexpected trial")
        pending.remove(key)
        seen.add(r["nonce"])
        check_chain(r)
        groups[key[1:]].append(r)
    if pending:
        raise ValueError("Missing trial")
    return groups


def validate_guards(rows):
    todo = set(product(range(4), GUARDS))
    expected = {
        "release": "sent",
        "focus": "stale",
        "swap": "stale",
        "pause": "revoked",
    }
    for r in rows:
        key = r["rep"], r["case"]
        case = r["case"]
        if r["kind"] != "guard" or key not in todo:
            raise ValueError("Duplicate or unexpected permission change")
        todo.remove(key)
        check_reply(r["reply"])
        if (
            r["early"] != "early"
            or r["hold_ms"] < 100
            or r["decision"] != expected[case]
        ):
            raise ValueError("Invalid dispatch policy")
        if r["same_ticket"] != (case in ("release", "pause")) or r["same_pixels"] != (
            case != "swap"
        ):
            raise ValueError("Unexpected focus or visual change")
        if case == "release":
            if r["callbacks"] != 1 or r["selected"] != r["blue"] or not r["marked"]:
                raise ValueError("Unconfirmed button callback")
        elif r["callbacks"] or r["selected"] != -1 or r["marked"]:
            raise ValueError("Stale action executed")
    if todo:
        raise ValueError("Incomplete permission controls")


def report(groups):
    print(
        "scenario mode chains_ok steps_ok steps capture_ms click_ms gap_ms total_ms extra_generations"
    )
    for scene, modes in MODES.items():
        for mode in modes:
            runs = groups[scene, mode]
            steps = [s for r in runs for s in r["steps"]]
            gaps = [
                s["gap_ms"] for s in steps if s["gap_ms"] is not None and s["correct"]
            ]
            good = [r["total_ms"] for r in runs if r["ok"]]
            print(
                scene,
                mode,
                sum(r["ok"] for r in runs),
                sum(s["correct"] for s in steps),
                len(steps),
                *(
                    round(median(s[k] for s in steps), 2)
                    for k in ("capture_ms", "click_ms")
                ),
                round(median(gaps), 2) if gaps else "-",
                round(median(good), 2) if good else "-",
                sum(bool(s["stale"]) for s in steps),
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument(
        "--guards", type=Path, default=ARCHIVE.with_name("mac-pipeline-guards.jsonl")
    )
    args = parser.parse_args()
    report(validate(read(args.archive)))
    validate_guards(read(args.guards))
    print("Release and invalidation controls passed")
