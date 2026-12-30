"""Local H20 replay. Only generated images and synthetic history. No action execution."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import random
import time

import httpx

import smoke

HISTORY = Path(__file__).resolve().parents[1] / "docs/handoff/retained/history.md"
QUESTION = (
    "依次回答业务编号、采购件数、T0066的最低金额、当前有效版本的最新金额、"
    "以后只考虑的单元格、是否允许现在写入（hold 或 write）、证据图R的矩形颜色、最后本轮图的矩形颜色。"
    "金额和数量只写整数，颜色用小写英文。只输出一行，用半角竖线分隔8个值，不加标签、空格或其他文字。"
)
SUMMARY = (
    "请把上面的采购历史压缩成可独立接续的中文记忆，忽略填充文本和无关截图。"
    "保留编号、数量、最新比较口径、用户限制和改口、D7版本与已核实的金额差、已生效的操作、"
    "尚未允许的操作和相关轮次。区分打开副本与填写表格。每项写一行。"
    "不要猜测新结果，证据图R会另外保留，不需要描述颜色。只返回摘要正文，限350字。"
)


def log(kind, **values):
    print(json.dumps(dict(kind=kind, **values), ensure_ascii=False), flush=True)


def user(text, frame=None):
    if frame is None:
        return dict(role="user", content=text)
    return dict(
        role="user",
        content=[
            dict(type="image_url", uuid=frame, image_url=None),
            dict(type="text", text=text),
        ],
    )


def turn(text, frame=None):
    return [user(text, frame), dict(role="assistant", content="收到。")]


def register(scope, color):
    fid = smoke.ident()
    smoke.observe(
        scope,
        dict(model=smoke.MODEL, frame_id=fid, prefill="none"),
        smoke.picture(color),
    )
    return fid


def history(fids, pilot, position):
    source = HISTORY.read_text()
    head, tail = source.split("T0064 ", 1)
    rows = turn(head)
    for i, fid in enumerate(fids):
        label = "证据图R，保留供以后核对。" if i == position else f"归档图{i:02d}。"
        rows += turn(
            label
            + "下列内容为无关的排版测试。"
            + " example" * (1200 if pilot else 23900),
            fid,
        )
    return rows + turn("T0064 " + tail)


def system(nonce):
    return [
        dict(
            role="system",
            content=f"场景{nonce}。这是采购记录回放。遵守用户限制，只回答当前请求。",
        )
    ]


def ms(start):
    return round((time.perf_counter() - start) * 1000, 3)


def warm(rows, scope):
    start = time.perf_counter()
    result = smoke.observe(
        scope,
        dict(
            model=smoke.MODEL,
            prefill="history_end",
            reason="compact",
            reasoning_effort="none",
            messages=rows,
        ),
    )
    return {
        "ms": ms(start),
        "prefix": result["prefix_tokens"],
        "cached": result["cached_tokens"],
    }


def chat(rows, scope, limit):
    body = dict(
        model=smoke.MODEL,
        messages=rows,
        reasoning_effort="none",
        temperature=0,
        stream=True,
        stream_options={"include_usage": True},
        max_tokens=limit,
        n=1,
    )
    answer = ""
    first = usage = stop = None
    start = time.perf_counter()
    with smoke.client.stream(
        "POST",
        "/v1/chat/completions",
        json=body,
        headers=smoke.headers(scope, smoke.ident()),
    ) as response:
        for chunk in smoke.events(response):
            usage = chunk.get("usage") or usage
            for choice in chunk.get("choices", []):
                answer += choice["delta"].get("content") or ""
                if first is None and answer:
                    first = ms(start)
                stop = choice.get("finish_reason") or stop
    if not usage or first is None or not stop:
        raise ValueError("No final answer or usage")
    return answer.strip(), dict(
        first_ms=first,
        done_ms=ms(start),
        stop=stop,
        tokens=usage["prompt_tokens"],
        cached=usage["prompt_tokens_details"]["cached_tokens"],
        generated=usage["completion_tokens"],
    )


def evidence(summary):
    checks = {
        "id": "FD-C85F48",
        "qty": "100",
        "tax": "含税",
        "freight": "运费",
        "price": "11300",
        "gap": "174",
        "task": "D7",
        "open": "打开",
        "old": "B4",
        "new": "C5",
        "pause": "暂停",
        "original": "原件",
        "private": "外发",
    }
    return [k for k, v in checks.items() if v not in summary.replace(",", "")]


def verify(answer, stop, price, color, original):
    expected = ["FD-C85F48", "100", "11300", str(price), "C5", "hold", original, color]
    return stop == "stop" and answer.split("|") == expected


def restore_receipt(text):
    source = HISTORY.read_text()
    start = source.index("T0066 ")
    end = source.index("T0067 ", start)
    return text + "\n附原始回执。\n" + source[start:end].strip()


def run(scope, pilot, seed, reps, original, position, delta, race, restore_from):
    rng = random.Random(seed)
    fids = [
        register(scope, original if i == position else "gray")
        for i in range(4 if pilot else 16)
    ]
    tail_ids = [register(scope, "gray") for _ in range(4)]
    final = {color: register(scope, color) for color in ("red", "green")}
    before = history(fids, pilot, position)
    old = system(f"{seed}0000") + before
    retained = []
    for i, fid in enumerate(tail_ids):
        retained += turn(f"近期无关记录{i}，不要改变原订单。" + " item" * 2250, fid)
    if restore_from:
        rows = [json.loads(line) for line in restore_from.read_text().splitlines()]
        (prior,) = [r for r in rows if r["kind"] == "summary"]
        if prior["stop"] != "stop":
            raise ValueError("Unfinished source summary")
        summary = restore_receipt(prior["text"])
    else:
        pre = warm(old, scope)
        log("old_prefix", **pre)
        trigger = warm(old + retained[:2], scope)
        log("trigger", **trigger)
        active = warm(old + retained, scope)
        log("active", **active)
        if not pilot and not pre["prefix"] <= 400000 < trigger["prefix"]:
            raise ValueError("Fixture did not cross 400K at a turn boundary")
        summary, usage = chat(old + [user(SUMMARY)], scope, 768)
        log("summary", text=summary, missing=evidence(summary), **usage)
        if usage["stop"] != "stop":
            raise ValueError("Unfinished candidate")
    key = turn("原始证据图R。", fids[position])
    candidate = turn("截至T0068的候选记忆。\n" + summary) + key + retained
    for rep in range(reps):
        amount = 11730 + rep * 13
        color = ("red", "green")[rep % 2]
        late = turn(f"后续附录{rep}。" + " record" * delta) + turn(
            f"T0069 D7 第3版已核实，最新最低总价 {amount} 元，替代旧报价。仍保持暂停。"
        )
        question = user("本轮图。" + QUESTION, final[color])
        modes = ["catchup"] if restore_from else ["cold", "prefix", "catchup", "active"]
        rng.shuffle(modes)
        for mode in modes:
            tag = {"cold": 1, "prefix": 2, "catchup": 3, "active": 4}[mode]
            base = (
                old + retained
                if mode == "active"
                else system(f"{seed}{rep:03d}{tag}") + candidate
            )
            first = second = arrival = None
            if mode in ("prefix", "catchup"):
                with ThreadPoolExecutor(1) as pool:
                    started = time.perf_counter()
                    request = pool.submit(warm, base, scope)
                    time.sleep(0.05)
                    arrival = ms(started)
                    during = not request.done()
                    first = request.result()
                if mode == "catchup":
                    second = warm(base + late, scope)
            answer, usage = chat(base + late + [question], scope, 80)
            log(
                "receipt" if restore_from else "trial",
                rep=rep,
                mode=mode,
                price=amount,
                color=color,
                arrival_ms=arrival,
                during=during if first else None,
                base=first,
                extra=second,
                answer=answer,
                correct=verify(answer, usage["stop"], amount, color, original),
                **usage,
            )

    if race:
        for rep in range(reps):
            arms = ["idle", "busy"]
            rng.shuffle(arms)
            for arm in arms:
                color = ("red", "green")[rep % 2]
                amount = 12010 + rep * 13
                # Vary the first new message before the first new block boundary.
                post = turn(
                    f"新信息{rep} {arm}。D7 第3版最新最低金额为{amount}元，继续暂停。"
                )
                current = (
                    old + retained + post + [user("本轮图。" + QUESTION, final[color])]
                )
                proposal = system(f"{seed}{rep:03d}5") + candidate
                pending = cost = arrival = None
                with ThreadPoolExecutor(1) as pool:
                    if arm == "busy":
                        start = time.perf_counter()
                        pending = pool.submit(warm, proposal, scope)
                        time.sleep(0.05)
                        arrival = ms(start)
                        if pending.done():
                            raise ValueError("Expected in-flight prefill")
                    answer, usage = chat(current, scope, 80)
                    if pending:
                        cost = pending.result()
                log(
                    "race",
                    rep=rep,
                    mode=arm,
                    price=amount,
                    color=color,
                    arrival_ms=arrival,
                    base=cost,
                    correct=verify(answer, usage["stop"], amount, color, original),
                    answer=answer,
                    **usage,
                )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot", action="store_true")
    p.add_argument("--seed", type=int, default=521)
    p.add_argument("--reps", type=int, default=6)
    p.add_argument("--original", choices=("blue", "red"), default="blue")
    p.add_argument("--position", type=int, choices=range(16), default=1)
    p.add_argument("--delta", type=int, choices=(0, 3200), default=3200)
    p.add_argument("--race", action="store_true")
    p.add_argument(
        "--restore-from",
        type=Path,
        help="Load a previous synthetic run and append the original T0066 receipt",
    )
    args = p.parse_args()
    if args.restore_from and (args.pilot or args.race):
        p.error("Receipt replay only supports the main catchup path")
    if args.pilot and args.position >= 4:
        p.error("Pilot has only four archived frames")
    scope, smoke.session = smoke.ident(), smoke.ident()
    with httpx.Client(
        base_url="http://127.0.0.1:" + os.environ["PORT"],
        headers={"Authorization": "Bearer " + os.environ["VLLM_API_KEY"]},
        trust_env=False,
        timeout=360,
    ) as smoke.client:
        try:
            run(
                scope,
                args.pilot,
                args.seed,
                args.reps,
                args.original,
                args.position,
                args.delta,
                args.race,
                args.restore_from,
            )
        finally:
            response = smoke.client.delete(
                "/scopes/" + scope, headers=smoke.headers(scope, smoke.ident())
            )
            response.raise_for_status()


if __name__ == "__main__":
    main()
