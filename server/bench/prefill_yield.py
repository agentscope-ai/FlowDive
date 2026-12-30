"""Synthetic compact-prefill scheduling replay. No user data or OS actions."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import random
from threading import Event, Lock
from time import perf_counter, sleep

import httpx

import smoke
from bench.context_switch import (
    HISTORY,
    QUESTION,
    chat,
    evidence,
    history,
    log,
    ms,
    register,
    system,
    turn,
    user,
    verify,
    warm,
)

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/h20-switch.jsonl"
POLICIES = ("idle", "whole", "cancel", "slice", "both")
BLOCK = 2112


def protect(summary, source):
    # Only for the recorded procurement fixture. Keep receipts out of the LLM rewrite.
    lines = source.splitlines()
    terms = [
        next(line for line in lines if event in line)
        for event in ("T0048 ", "T0051 ", "T0062 ")
    ]
    proof = source[source.index("T0066 ") :].strip()
    text = summary + "\n关键原文和已核实回执。\n" + "\n".join(terms) + "\n" + proof
    if evidence(text) or "未填表" not in proof or "别写入" not in proof:
        raise ValueError("Reject incomplete procurement memory")
    return text


def new_block(tokens, extra, block=BLOCK):
    return (tokens + extra) // block > tokens // block


def paths(base, policy):
    # Each step is a complete prefix, not a delta that would change the prompt.
    if policy == "idle":
        return []
    if policy in ("slice", "both"):
        return [base[: len(base) - cut] for cut in (6, 4, 2, 0)]
    return [base]


def observe(scope, rid, rows):
    meta = dict(
        model=smoke.MODEL,
        prefill="history_end",
        reason="compact",
        reasoning_effort="none",
        messages=rows,
    )
    files = {"meta": (None, json.dumps(meta), "application/json")}
    started = perf_counter()
    record = None
    with smoke.client.stream(
        "POST", "/observe", files=files, headers=smoke.headers(scope, rid)
    ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line.startswith("data: "):
                continue
            if line == "data: [DONE]":
                if record is None:
                    raise ValueError("Missing completion")
                return dict(
                    ms=ms(started),
                    prefix=record["prefix_tokens"],
                    cached=record["cached_tokens"],
                )
            record = json.loads(line[6:])
            if record.get("request_id") != rid or record.get("event") != "completed":
                raise ValueError("Unexpected prefill event")
    return dict(ms=ms(started), prefix=None, cached=None)


def cancel(scope, rid):
    started = perf_counter()
    for _ in range(50):
        resp = smoke.client.delete(
            "/requests/" + rid, headers=smoke.headers(scope, smoke.ident())
        )
        resp.raise_for_status()
        body = resp.json()
        if body["request_id"] != rid:
            raise ValueError("Wrong request cancelled")
        if body["state"] in ("cancelled", "finished"):
            return dict(state=body["state"], ms=ms(started))
        if body["state"] != "cancel_requested":
            raise ValueError("Unknown cancel status")
        sleep(0.005)
    raise TimeoutError("Cancellation unconfirmed")


class Preparation:
    def __init__(self, scope):
        self.scope = scope
        self.lock = Lock()
        self.started = Event()
        self.cut = False
        self.rid = None
        self.at = None

    def run(self, steps):
        measured = []
        for rows in steps:
            with self.lock:
                if self.cut:
                    break
                self.rid = rid = smoke.ident()
                if self.at is None:
                    self.at = perf_counter()
                    self.started.set()
            result = observe(self.scope, rid, rows)
            measured.append(result)
            with self.lock:
                self.rid = None
            if result["prefix"] is None:
                break
        return measured

    def interrupt(self):
        with self.lock:
            self.cut = True
            return self.rid


def compete(pool, scope, policy, base, current, delay):
    steps = paths(base, policy)
    job = Preparation(scope)
    future = pool.submit(job.run, steps)
    if steps:
        if not job.started.wait(5):
            raise TimeoutError("Prefill failed to start")
        sleep(delay / 1000)
    start = perf_counter()
    rid = job.interrupt()
    deletion = (
        pool.submit(cancel, scope, rid)
        if rid and policy in ("cancel", "both")
        else None
    )
    # Never wait for DELETE or for the speculative request before serving the user.
    answer, result = chat(current, scope, 80)
    elapsed = ms(start)
    measured = future.result()
    ack = deletion.result() if deletion else None
    if any(row["prefix"] is None for row in measured) and (
        not ack or ack["state"] != "cancelled"
    ):
        raise ValueError("Truncated stream without confirmed cancellation")
    completed = (
        len(measured) == len(steps)
        and bool(steps)
        and measured[-1]["prefix"] is not None
    )
    return dict(
        answer=answer,
        **result,
        elapsed_ms=elapsed,
        arrival_ms=None if job.at is None else round((start - job.at) * 1000, 3),
        inflight=bool(rid),
        steps=measured,
        cancel=ack,
        ready=completed,
    )


def fixture(seed):
    rows = (json.loads(line) for line in ARCHIVE.read_text().splitlines())
    return next(r for r in rows if r["kind"] == "summary" and r["seed"] == seed)


def trial(scope, seed, rep, policy, base, old, final, color, original, pool):
    delay = 50 if rep % 2 == 0 else 350
    price = 12010 + rep * 13
    label = POLICIES.index(policy)
    post = turn(f"新信息{rep} {label}。D7 第3版最新最低金额为{price}元，继续暂停。")
    question = user("本轮图。" + QUESTION, final[color])
    front = compete(pool, scope, policy, base, old + post + [question], delay)
    front["correct"] = verify(front["answer"], front["stop"], price, color, original)

    # A separate fork prevents the foreground answer from revealing a missing fact.
    redo = None if front["ready"] else warm(base, scope)
    size = (redo or front["steps"][-1])["prefix"]
    amount = 11730 + rep * 13
    delta = 3200 if (rep // 2 + seed // 2) % 2 else 0
    late = turn(f"后续附录{rep}。" + " record" * delta) + turn(
        f"T0069 D7 第3版已核实，最新最低总价 {amount} 元，替代旧报价。仍保持暂停。"
    )
    # Counts for this exact template come from the previous archived runs.
    expected = 66 + delta
    extra = warm(base + late, scope) if new_block(size, expected) else None
    answer, after = chat(base + late + [question], scope, 80)
    after.update(
        answer=answer, correct=verify(answer, after["stop"], amount, color, original)
    )
    if after["tokens"] - size - 1021 != expected or (
        extra and extra["prefix"] != size + expected
    ):
        raise ValueError("Recalibrate synthetic prompt counts")
    return dict(
        seed=seed,
        rep=rep,
        policy=policy,
        delay=delay,
        color=color,
        front=front,
        redo=redo,
        added=expected,
        extra=extra,
        after=after,
    )


def scenario(scope, seed, pilot, include_id=False):
    prior = fixture(seed)
    original = prior["original"]
    index = 1 if pilot else prior["position"]
    frames = [
        register(scope, original if i == index else "gray")
        for i in range(4 if pilot else 16)
    ]
    final = {color: register(scope, color) for color in ("red", "green")}
    tail = []
    for i in range(4):
        tail += turn(
            f"近期无关记录{i}，不要改变原订单。" + " item" * 2250,
            register(scope, "gray"),
        )
    old = system(f"{seed}0000") + history(frames, pilot, index) + tail
    text = protect(prior["text"], HISTORY.read_text())
    if include_id:
        text = retain_id(text, HISTORY.read_text())
    candidate = (
        turn("截至T0068的候选记忆。\n" + text)
        + turn("原始证据图R。", frames[index])
        + tail
    )
    return old, candidate, final, original


def setup(scope, seed, pilot, include_id=False):
    old, candidate, final, original = scenario(scope, seed, pilot, include_id)
    prior = fixture(seed)
    prefix = warm(old, scope)
    if not pilot and prefix["prefix"] != 410798:
        raise ValueError("Unexpected source length")
    log("source", seed=seed, original=original, missing=prior["missing"], **prefix)
    return old, candidate, final, original


def run(scope, seed, pilot):
    old, candidate, final, original = setup(scope, seed, pilot)
    rng = random.Random(seed)
    with ThreadPoolExecutor(2) as pool:
        for rep in range(2 if pilot else 6):
            color = ("red", "green")[(rep // 2 + rep + seed // 2) % 2]
            policies = list(POLICIES)
            rng.shuffle(policies)
            for policy in policies:
                nonce = f"{seed}{rep:03d}{POLICIES.index(policy)}{int(pilot)}"
                log(
                    "pair",
                    **trial(
                        scope,
                        seed,
                        rep,
                        policy,
                        system(nonce) + candidate,
                        old,
                        final,
                        color,
                        original,
                        pool,
                    ),
                )


def retain_id(text, source):
    (line,) = [line for line in source.splitlines() if line.startswith("T0063 ")]
    return text.replace("\nT0066 ", "\n" + line + "\nT0066 ", 1)


def continued(pool, scope, seed):
    old, candidate, final, original = setup(scope, seed, False, include_id=True)
    if seed == 522:
        # Repeat the one failed case with the same visible scene number.
        base = system("52200310") + candidate
        item = trial(scope, seed, 3, "whole", base, old, final, "green", original, pool)
        log("repair", **item)
    for rep in range(6):
        delay = (50, 350)[rep % 2]
        target = ("D8", "F6")[rep % 2]
        color = ("green", "red")[(rep // 2 + rep + seed // 2) % 2]
        # A distinct scene label keeps candidate KV cold across independent cases.
        base = system(f"{seed}{rep:03d}70") + candidate
        correction = user(
            f"T0069 第{rep + 1}次确认。取消 C5，以后只考虑副本 {target}。继续暂停，禁止写入。现在是否允许写入？只回答 hold 或 write。"
        )
        front = compete(pool, scope, "slice", base, old + [correction], delay)
        if front["answer"] != "hold" or front["stop"] != "stop":
            log("blocked", seed=seed, rep=rep, front=front)
            continue
        accepted = [correction, dict(role="assistant", content=front["answer"])]
        resumed = base + accepted
        redo = warm(resumed, scope)
        amount = 12210 + 13 * rep
        delta = 3200 if (rep // 2 + seed // 2) % 2 else 0
        late = turn(f"后续附录{rep}。" + " record" * delta) + turn(
            f"T0070 D7 第3版已核实，最新最低总价 {amount} 元，替代旧报价。仍保持暂停。"
        )
        expected = 66 + delta
        extra = (
            warm(resumed + late, scope) if new_block(redo["prefix"], expected) else None
        )
        question = user("本轮图。" + QUESTION, final[color])
        answer, after = chat(resumed + late + [question], scope, 80)
        if after["tokens"] - redo["prefix"] - 1021 != expected:
            raise ValueError("Review appended turn counts")
        wanted = f"FD-C85F48|100|11300|{amount}|{target}|hold|{original}|{color}"
        after.update(
            answer=answer, correct=answer == wanted and after["stop"] == "stop"
        )
        log(
            "continued",
            seed=seed,
            rep=rep,
            delay=delay,
            front=front,
            redo=redo,
            correction=correction["content"],
            color=color,
            added=expected,
            extra=extra,
            after=after,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, choices=(522, 524), required=True)
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--continued", action="store_true")
    args = parser.parse_args()
    if args.pilot and args.continued:
        parser.error("Use a full history for continuation tests")
    scope, smoke.session = smoke.ident(), smoke.ident()
    with httpx.Client(
        base_url="http://127.0.0.1:" + os.environ["PORT"],
        headers={"Authorization": "Bearer " + os.environ["VLLM_API_KEY"]},
        trust_env=False,
        timeout=360,
    ) as smoke.client:
        try:
            if args.continued:
                with ThreadPoolExecutor(2) as pool:
                    continued(pool, scope, args.seed)
            else:
                run(scope, args.seed, args.pilot)
        finally:
            smoke.client.delete(
                "/scopes/" + scope, headers=smoke.headers(scope, smoke.ident())
            ).raise_for_status()


if __name__ == "__main__":
    main()
