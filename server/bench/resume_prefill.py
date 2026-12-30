"""Single-H20 replay of three interruptions in one compact-history rebuild."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
import random
from time import perf_counter, sleep

import httpx

import smoke
from bench.context_switch import chat, log, ms, system, turn, user, warm
from bench.prefill_yield import BLOCK, setup

PLANS = ("idle", "turn", "fixed", "adaptive", "single")
LENGTH = 30000
BUDGET_MS = 300
GUARD = 48
HEAD = "存档附录。开头标记为松树。忽略中间的英文填充词。"
END = "附录到此结束。末尾标记为月亮。"
QUESTION = (
    "本轮图。依次回答采购业务编号、T0066的最低金额、当前有效版本的最新金额、"
    "现在仅考虑的单元格、是否允许现在写入（hold 或 write）、证据图R的矩形颜色、"
    "本轮图的矩形颜色、存档附录的开头标记和末尾标记。"
    "金额只写整数，颜色用小写英文，两个标记用原文。只输出一行9个值，半角竖线分隔，不加其他文字。"
)


def appendix(n=LENGTH):
    text = HEAD + " record" * n
    if n == LENGTH:
        return turn(text + END)
    # Only the speculative request sees this shortened, read-only copy.
    return [user(text)]


def blocks(policy, last):
    if policy == "single":
        return 1
    if policy == "fixed":
        return 2
    if policy != "adaptive":
        raise ValueError("Expected text scheduling policy")
    cost = last["ms"]
    work = last["prefix"] - last["cached"]
    return max(1, min(3, int(BUDGET_MS * work / cost / BLOCK)))


class Rebuild:
    def __init__(self, base, policy):
        self.base = base
        self.policy = policy
        self.offset = 0
        self.measures = []

    @property
    def full(self):
        return self.base[:-6] + appendix() + self.base[-6:]

    def next_step(self):
        if not self.measures:
            return self.base[:-6], 0, 0
        if self.offset == LENGTH:
            # Three recent image turns remain after the appendix.
            tail = sum(s["offset"] == LENGTH for s in self.measures)
            if tail > 3:
                return None
            return self.full[: len(self.full) - 6 + tail * 2], LENGTH, 0
        target = LENGTH
        count = 0
        if self.policy != "turn":
            last = self.measures[-1]
            count = blocks(self.policy, last)
            # Estimate new filler in this fixture, then re-anchor on the actual server count.
            limit = (last["prefix"] // BLOCK + count) * BLOCK + GUARD
            target = min(LENGTH, self.offset + limit - last["prefix"])
        return self.base[:-6] + appendix(target), target, count

    def record(self, item, result):
        _, offset, count = item
        if self.measures and result["prefix"] <= self.measures[-1]["prefix"]:
            raise ValueError("Prefix did not advance")
        self.offset = offset
        self.measures.append(dict(**result, offset=offset, blocks=count))


def edits(rep, tag):
    target = ("D8", "F6")[rep % 2]
    price = 12120 + rep * 13
    first = "F6" if target == "D8" else "D8"
    messages = [
        f"第{rep}批{tag}。取消 C5，改成副本 {first}，继续暂停。",
        f"再改一下，取消 {first}，以后只考虑副本 {target}，仍然暂停。",
        f"D7 第3版已核实，最新最低总价 {price} 元，替代旧报价。继续暂停，禁止写入。",
    ]
    return (
        [user(s + "现在允许写入吗？只答 hold 或 write。") for s in messages],
        target,
        price,
    )


def run_case(pool, scope, old, base, final, original, policy, rep):
    tag = PLANS.index(policy)
    corrections, target, price = edits(rep, tag)
    rebuild = Rebuild(base, policy)
    added = []
    fronts = []
    delay = (50, 100)[rep % 2]
    for change in corrections:
        current = old + added + [change]
        task = None
        item = None
        if policy != "idle":
            item = rebuild.next_step()
            if not item:
                raise ValueError("No next step to interrupt")
            started = perf_counter()
            task = pool.submit(warm, item[0], scope)
            sleep(delay / 1000)
            if task.done():
                raise ValueError("Missed the intended overlap")
        arrival = ms(started) if task else None
        answer, result = chat(current, scope, 16)
        if task:
            rebuild.record(item, task.result())
        fronts.append(dict(arrival_ms=arrival, answer=answer, **result))
        if answer != "hold" or result["stop"] != "stop":
            return dict(fronts=fronts, blocked=True, steps=rebuild.measures)
        added += [change, dict(role="assistant", content=answer)]
    # Continue in small pieces during subsequent idle time. Commit only complete turns.
    start = perf_counter()
    if policy != "idle":
        while item := rebuild.next_step():
            rebuild.record(item, warm(item[0], scope))
    resumed = rebuild.full + added
    if policy == "idle":
        pre = warm(rebuild.full, scope)
    else:
        pre = None
    resume_ms = ms(start)
    color = ("red", "green")[rep % 2]
    answer, result = chat(resumed + [user(QUESTION, final[color])], scope, 80)
    expected = f"FD-C85F48|11300|{price}|{target}|hold|{original}|{color}|松树|月亮"
    return dict(
        fronts=fronts,
        blocked=False,
        steps=rebuild.measures,
        idle_pre=pre,
        resume_ms=resume_ms,
        after=dict(answer=answer, **result),
        correct=answer == expected and result["stop"] == "stop",
    )


def run(scope, seed, pilot):
    old, candidate, final, original = setup(scope, seed, pilot, include_id=True)
    active = old[:-6] + appendix() + old[-6:]
    log("active", seed=seed, **warm(active, scope))
    rng = random.Random(seed + 91)
    with ThreadPoolExecutor(1) as pool:
        for rep in range(1 if pilot else 4):
            plans = list(PLANS)
            rng.shuffle(plans)
            for policy in plans:
                # Distinct numeric prefixes for cold candidates, as in the first replay.
                nonce = f"{seed}{rep:03d}{PLANS.index(policy)}{int(pilot)}9"
                base = system(nonce) + candidate
                result = run_case(
                    pool, scope, active, base, final, original, policy, rep
                )
                log("case", seed=seed, rep=rep, policy=policy, **result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, choices=(522, 524), required=True)
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    scope, smoke.session = smoke.ident(), smoke.ident()
    with httpx.Client(
        base_url="http://127.0.0.1:" + os.environ["PORT"],
        headers={"Authorization": "Bearer " + os.environ["VLLM_API_KEY"]},
        timeout=360,
        trust_env=False,
    ) as smoke.client:
        try:
            run(scope, args.seed, args.pilot)
        finally:
            smoke.client.delete(
                "/scopes/" + scope, headers=smoke.headers(scope, smoke.ident())
            ).raise_for_status()


if __name__ == "__main__":
    main()
