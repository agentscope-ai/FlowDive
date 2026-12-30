"""One fresh card list per request. No real task management or model tools."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter

import httpx

from bench import qwen_writing as writing
from bench.hybrid_cases import CASES, render, scene
from bench.target_latency import vllm


def parse(view, response):
    if response["metrics"].get("stop", "stop") != "stop":
        return None
    try:
        choice = json.loads(response["answer"])
    except ValueError:
        return None
    if choice in (["none"], ["ask"], ["list"], ["missing"]):
        return choice
    if not isinstance(choice, list) or len(choice) != 3:
        return None
    op, label, revision = choice
    if op not in ("query", "cancel", "update") or type(revision) is not int:
        return None
    if any(r.task == label and r.revision == revision for r in view.snapshot):
        return choice
    return None


def state(view, choice):
    if view.snapshot != view.current() or not view.snapshot:
        return "withdrawn"
    if choice == ["clarify"]:
        return "clarify"
    if choice is None:
        return "rejected"
    return view.replay(choice)


def route(primary):
    if primary is None:
        return "fallback"
    if primary[0] == "cancel":
        return "verify"
    return "direct"


def guarded(primary, second):
    proposed = primary if primary is not None else second
    if proposed and proposed[0] == "cancel" and primary != second:
        return ["clarify"]
    return proposed


def attempt(generate, text):
    start = perf_counter()
    metrics, answer = generate(text)
    return dict(metrics=metrics, answer=answer, elapsed_ms=writing.elapsed(start))


def trial(text, front, back, *, setup=scene):
    view, cards = setup()
    request = render(cards, text)
    start = perf_counter()
    one = attempt(front, request)
    primary = parse(view, one)
    decision = route(primary)
    if view.snapshot != view.current() or not view.snapshot:
        raise ValueError("Request withdrawn before routing")
    proposed = primary
    plain_ms = writing.elapsed(start)
    second = two = None
    if decision != "direct":
        two = attempt(back, request)
        second = parse(view, two)
        if decision == "fallback":
            proposed = second
            plain_ms = writing.elapsed(start)
    protected = guarded(primary, second)
    checked_ms = writing.elapsed(start)
    # Only the guarded path is dispatched into the in-memory fixture.
    result = state(view, protected)
    return dict(
        text=text,
        prompt=request,
        front=one,
        back=two,
        route=decision,
        plain=proposed,
        protected=protected,
        plain_ms=plain_ms,
        checked_ms=checked_ms,
        result=result,
        total_ms=writing.elapsed(start),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--env-file", required=True, type=Path)
    args = p.parse_args()
    with httpx.Client(
        base_url=f"http://127.0.0.1:{int(os.environ['PORT'])}",
        headers={"Authorization": "Bearer " + os.environ["VLLM_API_KEY"]},
        timeout=45,
        trust_env=False,
    ) as client:

        def front(text):
            return vllm(client, text)

        def back(text):
            return writing.generate(args.env_file, text, perf_counter(), "none")

        front("只回复 OK")
        with args.out.open("x") as out:
            for idx, text in enumerate(CASES, 1):
                row = trial(text, front, back)
                print(json.dumps(row, ensure_ascii=False), file=out, flush=True)
                print(
                    idx,
                    row["route"],
                    row["plain"],
                    row["plain_ms"],
                    row["result"],
                    row["checked_ms"],
                    flush=True,
                )


if __name__ == "__main__":
    main()
