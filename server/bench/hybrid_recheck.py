"""Deliberate regression cases. Keep separate from the 32 fresh requests."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter

import httpx

from bench import qwen_writing as writing
from bench.delegate_targets import CALLER, View, fixture
from bench.hybrid import attempt, guarded, parse, state
from bench.target_latency import single_text, vllm
from bench.target_short import short

PREVIOUS = ("unclear", "new2", "details3", "swapped3", "later8")


def card_view(case):
    slots, grants, _ = fixture("swapped" if case == "swapped3" else "details")
    return View(slots, CALLER, grants)


def run(client, envfile, case):
    view = card_view(case)
    original, mapping = short(case)
    request = single_text(case)
    start = perf_counter()
    front = attempt(
        lambda t: vllm(client, t, short=True, choices=list(mapping)), original
    )
    if front["metrics"]["stop"] != "stop":
        raise ValueError("Incomplete selection")
    primary = mapping[front["answer"]]
    extra = None
    second = None
    if primary[0] == "cancel":
        extra = attempt(
            lambda t: writing.generate(envfile, t, perf_counter(), "none"), request
        )
        second = parse(view, extra)
    result = guarded(primary, second)
    return dict(
        case=case,
        front=front,
        back=extra,
        primary=primary,
        protected=result,
        status=state(view, result),
        total_ms=writing.elapsed(start),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--env-file", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    with (
        httpx.Client(
            base_url=f"http://127.0.0.1:{int(os.environ['PORT'])}",
            headers={"Authorization": "Bearer " + os.environ["VLLM_API_KEY"]},
            timeout=45,
            trust_env=False,
        ) as client,
        args.out.open("x") as f,
    ):
        for case in PREVIOUS:
            row = run(client, args.env_file, case)
            print(json.dumps(row, ensure_ascii=False), file=f, flush=True)
            print(case, row["primary"], row["status"], row["total_ms"], flush=True)
