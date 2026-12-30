"""Paired synthetic action-format diagnostic. No desktop action is dispatched."""

import argparse
import asyncio
import csv
import json
import os
import random
import re
import sys
from pathlib import Path
from time import perf_counter as now

import httpx

import smoke
from bench.overlap import close, history, judge, message, ms, payload, screen, stream

STRICT = "点击最新画面中的绿色按钮。只输出一行 click:X,Y，X 和 Y 只能由数字组成。使用半角标点，不加空格、括号或其他文字。"


def cases(paths):
    rng = random.Random(516)
    samples = []
    controls = {}
    for path in paths:
        with path.open() as data:
            for row in csv.DictReader(data):
                args = (int(row["index"]), row["size"], int(row["right"]))
                if row["result"] == "correct":
                    controls.setdefault(args[1:], []).append(args)
                else:
                    samples.append(("failed", *args))
    for values in controls.values():
        rng.shuffle(values)
    for _, _, size, right in samples.copy():
        samples.append(("matched", *controls[size, right].pop()))
    for i in range(60):
        for side in (0, 1):
            samples.append(("fresh", 5160000 + i, "short" if i < 20 else "cross", side))
    rng.shuffle(samples)
    for dataset, idx, size, right in samples:
        order = ["original", "strict"]
        rng.shuffle(order)
        for pos, variant in enumerate(order):
            yield dataset, idx, size, right, pos, variant


def diagnose(text, stop, right):
    """Count malformed answers by shape. Only the unchanged judge can pass a command."""
    result = judge(text, stop, right)
    if result != "invalid":
        return result, "valid", result
    raw = text.strip()
    pattern = re.sub("[0-9]+", "N", raw)
    pattern = re.sub(r"\s+", "_", pattern)
    pattern = re.sub(r"[^N:：,，()（）_\[\]]+", "?", pattern.removeprefix("click"))[:36]
    numbers = re.findall("[0-9]+", raw)
    target = (
        judge("click:" + ",".join(numbers), "stop", right)
        if len(numbers) == 2
        else "unknown"
    )
    return result, pattern, target


async def run(client, images, case):
    dataset, index, size, right, pos, variant = case
    scope = smoke.ident()
    last = message(smoke.ident(), images[right])
    if variant == "strict":
        last["content"][1]["text"] = STRICT
    body = payload(history(index, size) + [last])
    text = ""
    stop = done = usage = None
    start = now()
    try:
        async for data in stream(
            client, "/v1/chat/completions", scope, smoke.ident(), json=body
        ):
            if data is None:
                done = now()
                continue
            usage = data.get("usage") or usage
            for choice in data.get("choices", []):
                text += choice["delta"].get("content") or ""
                stop = choice.get("finish_reason") or stop
    finally:
        await close(client, scope)
    if (
        done is None
        or not usage
        or usage["prompt_tokens_details"]["cached_tokens"] != 0
    ):
        raise ValueError("Missing result or unintended cache match")
    result, shape, target = diagnose(text, stop, right)
    return dict(
        dataset=dataset,
        index=index,
        size=size,
        right=right,
        position=pos,
        variant=variant,
        tokens=usage["prompt_tokens"],
        generated=usage["completion_tokens"],
        stop=stop,
        result=result,
        shape=shape,
        diagnostic_target=target,
        complete_ms=ms(done, start),
    )


def verify(paths, rows):
    fields = ("dataset", "index", "size", "right", "position", "variant")
    for expected, row in zip(cases(paths), rows, strict=True):
        if tuple(row[key] for key in fields) != expected:
            raise ValueError("Missing, duplicated or reordered trial")
        tokens = (1031 if row["size"] == "short" else 2550) + 21 * (
            row["variant"] == "strict"
        )
        if row["tokens"] != tokens:
            raise ValueError("Input length changed on the pinned template")
        if row["result"] == "correct" and (
            row["shape"] != "valid" or row["stop"] != "stop"
        ):
            raise ValueError("Malformed action counted as correct")


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs=2, type=Path)
    parser.add_argument(
        "--check", action="store_true", help="Validate JSONL from stdin and emit CSV"
    )
    args = parser.parse_args()
    if args.check:
        rows = [json.loads(line) for line in sys.stdin]
        verify(args.inputs, rows)
        writer = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        return
    images = [screen(False), screen(True)]
    smoke.session = smoke.ident()
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:" + os.getenv("PORT", "18843"),
        headers={"Authorization": "Bearer " + os.environ["VLLM_API_KEY"]},
        timeout=60,
        trust_env=False,
    ) as client:
        for case in cases(args.inputs):
            print(json.dumps(await run(client, images, case)), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
