"""Replay synthetic screen changes and interruptions. Never dispatch a real action."""

import argparse
import asyncio
import base64
from io import BytesIO
import json
import os
import random
import re
from time import perf_counter as now

import httpx
from PIL import Image, ImageDraw

import smoke


def screen(right):
    image = Image.new("RGB", (1280, 736), "#f2f4f8")
    draw = ImageDraw.Draw(image)
    for i, x in enumerate((320, 960)):
        draw.rounded_rectangle(
            (x - 150, 268, x + 150, 468),
            radius=32,
            fill="#12b561" if i == right else "#e3434c",
        )
    buf = BytesIO()
    image.save(buf, format="JPEG", quality=91)
    return buf.getvalue()


def judge(text, stop, right):
    match = re.fullmatch(r"click:([0-9]{1,4}),([0-9]{1,4})", text.strip())
    if not match or stop != "stop":
        return "invalid"
    x, y = map(int, match.groups())
    for side, cx in enumerate((320, 960)):
        dx = max(0, abs(x - cx) - 118)
        dy = max(0, abs(y - 368) - 68)
        if dx * dx + dy * dy <= 32**2:
            return "correct" if side == right else "wrong"
    return "outside"


def history(index, size):
    rows = [
        dict(
            role="system",
            content=f"场景编号{index:08d}。画面有左右两个按钮，中心坐标分别为(320,368)与(960,368)。根据最新截图只输出一条动作 click:x,y，把 x,y 换成目标中心的像素坐标，不要输出其他内容。",
        )
    ]
    if size == "cross":
        table = "\n".join(f"item {i:04d}  status ok" for i in range(150))
        rows += [
            dict(role="user", content="核对下面已经完成的记录。\n" + table),
            dict(role="assistant", content="done"),
        ]
    return rows


def message(fid, jpeg):
    url = (
        None
        if jpeg is None
        else {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}
    )
    return dict(
        role="user",
        content=[
            dict(type="image_url", uuid=fid, image_url=url),
            dict(
                type="text",
                text="点击最新画面中的绿色按钮。只输出一条动作，输出后立即停止。",
            ),
        ],
    )


def ms(end, start):
    return None if end is None else round(1000 * (end - start), 3)


async def stream(client, path, scope, rid, **kwargs):
    async with client.stream(
        "POST", path, headers=smoke.headers(scope, rid), **kwargs
    ) as response:
        response.raise_for_status()
        async for line in response.aiter_lines():
            if not line.startswith("data: "):
                continue
            if line == "data: [DONE]":
                yield None
                return
            item = json.loads(line[6:])
            if "error" in item:
                raise RuntimeError(item["error"])
            yield item


def payload(messages, limit=32):
    return dict(
        model=smoke.MODEL,
        messages=messages,
        reasoning_effort="none",
        temperature=0,
        max_tokens=limit,
        stream=True,
        stream_options={"include_usage": True},
        n=1,
    )


async def action(client, scope, hist, fid, jpeg, right, t0):
    sent = now()
    first = usage = stop = done = None
    answer = ""
    body = payload(hist + [message(fid, jpeg)])
    async for data in stream(
        client, "/v1/chat/completions", scope, smoke.ident(), json=body
    ):
        if data is None:
            done = now()
            continue
        usage = data.get("usage") or usage
        for choice in data.get("choices", []):
            answer += choice["delta"].get("content") or ""
            if answer and first is None:
                first = now()
            stop = choice.get("finish_reason") or stop
    if not done or not usage:
        raise RuntimeError("Incomplete current stream")
    result = judge(answer, stop, right)
    return dict(
        sent_ms=ms(sent, t0),
        first_ms=ms(first, t0),
        complete_ms=ms(done, t0),
        result=result,
        stop=stop,
        inline=int(jpeg is not None),
        tokens=usage["prompt_tokens"],
        cached=usage["prompt_tokens_details"]["cached_tokens"],
        generated=usage["completion_tokens"],
    )


class Old:
    def __init__(self, client, scope):
        self.client, self.scope = client, scope
        self.rid = smoke.ident()
        self.started = asyncio.Event()
        self.ready = asyncio.Event()
        self.at = self.registered = self.end = self.ack = None
        self.completed = False
        self.status = "skip"
        self.deltas = []
        self.accepting = True
        self.result = "incomplete"
        self.eligible = False
        self.decision = None

    async def generate(self, hist, fid, jpeg, right):
        body = payload(hist + [message(fid, jpeg)])
        self.at = now()
        answer, stop = "", None
        async for data in stream(
            self.client, "/v1/chat/completions", self.scope, self.rid, json=body
        ):
            if data is None:
                self.completed = True
                self.decision = now()
                self.result = judge(answer, stop, right)
                # Dry run only. Invalidate locally even when the server finishes late.
                self.eligible = self.accepting and self.result == "correct"
                continue
            for choice in data.get("choices", []):
                content = choice["delta"].get("content") or ""
                if content:
                    self.deltas.append(now())
                    answer += content
                    if not self.ready.is_set():
                        self.registered = self.deltas[0]
                        self.ready.set()
                stop = choice.get("finish_reason") or stop
        self.end = now()
        if not self.ready.is_set():
            raise RuntimeError("Missing initial content on old stream")

    async def observe(self, hist, fid, jpeg, mode):
        meta = dict(model=smoke.MODEL, frame_id=fid, prefill=mode)
        if mode == "image_end":
            meta.update(messages=hist, reasoning_effort="none")
        files = {
            "meta": (None, json.dumps(meta, ensure_ascii=False), "application/json"),
            "frame": ("screen.jpg", jpeg, "image/jpeg"),
        }
        self.at = now()
        self.started.set()
        async for data in stream(
            self.client, "/observe", self.scope, self.rid, files=files
        ):
            if data is None:
                self.completed = True
            elif data["event"] == "frame_registered":
                self.registered = now()
                self.ready.set()
            elif data["event"] != "completed":
                raise RuntimeError(data["event"])
        self.end = now()

    async def cancel(self):
        await self.ready.wait()
        if self.end is not None:
            return
        url = "/requests/" + self.rid
        reply = await self.client.delete(
            url, headers=smoke.headers(self.scope, smoke.ident())
        )
        self.ack = now()
        reply.raise_for_status()
        self.status = reply.json()["state"]

    async def report(self, t0):
        state = "finished"
        if self.ack is not None:
            reply = await self.client.delete(
                "/requests/" + self.rid,
                headers=smoke.headers(self.scope, smoke.ident()),
            )
            reply.raise_for_status()
            state = reply.json()["state"]
        if state not in ("cancelled", "finished") or (
            not self.completed and state != "cancelled"
        ):
            raise RuntimeError("Old request was not settled")
        return dict(
            actual_ms=ms(t0, self.at),
            ready_ms=ms(self.registered, self.at),
            ack_ms=ms(self.ack, t0),
            ack=self.status,
            state=state,
            old_end_ms=ms(self.end, t0),
            late=sum(t >= t0 for t in self.deltas),
            after_ack=sum(t >= self.ack for t in self.deltas) if self.ack else 0,
        )


async def trial(client, images, index, size, mode, change, policy, delay, right):
    scope = smoke.ident()
    hist = history(index, size)
    fid = smoke.ident()
    old = Old(client, scope)
    try:
        async with asyncio.TaskGroup() as group:
            if mode == "generate":
                group.create_task(old.generate(hist, fid, images[not right], not right))
                await old.ready.wait()
                origin = old.registered
            elif mode != "direct":
                task = group.create_task(
                    old.observe(hist, fid, images[right ^ change], mode)
                )
                await old.started.wait()
                origin = old.at
            if mode != "direct":
                await asyncio.sleep(max(0, origin + delay / 1000 - now()))
            t0 = now()
            old.accepting = False
            if policy == "wait":
                await task
            elif policy == "cancel" and old.end is None:
                group.create_task(old.cancel())
            inline = change or not old.ready.is_set()
            row = await action(
                client,
                scope,
                hist,
                smoke.ident() if change else fid,
                images[right] if inline else None,
                right,
                t0,
            )
        if mode != "direct":
            row.update(await old.report(t0))
        if mode == "generate":
            row.update(
                old_result=old.result,
                old_decision_ms=ms(old.decision, t0),
                old_eligible=int(old.eligible),
                from_first_ms=ms(t0, old.registered),
            )
        return row
    finally:
        await close(client, scope)


async def close(client, scope):
    response = await client.delete(
        "/scopes/" + scope, headers=smoke.headers(scope, smoke.ident())
    )
    response.raise_for_status()


def plans(interruptions=False):
    if interruptions:
        for delay in (0, 10, 20, 40):
            for policy in ("parallel", "cancel"):
                yield "generate", True, policy, delay
        return
    yield "direct", False, "direct", 0
    for delay in (0, 30, 60, 120, 240):
        for mode in ("none", "image_end"):
            for change in (False, True):
                for policy in ("wait", "parallel", "cancel"):
                    if change or policy != "cancel":
                        yield mode, change, policy, delay


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=6)
    parser.add_argument("--seed", type=int, default=514)
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--interrupt", action="store_true")
    args = parser.parse_args()
    if not 0 < args.repeats < 98 or not 1 <= args.seed <= 9999:
        parser.error("Use 1–97 repetitions and seed 1–9999")
    rng = random.Random(args.seed)
    images = [screen(False), screen(True)]
    smoke.session = smoke.ident()
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:" + os.getenv("PORT", "18843"),
        headers={"Authorization": "Bearer " + os.environ["VLLM_API_KEY"]},
        timeout=90,
        trust_env=False,
    ) as client:
        (await client.get("/health")).raise_for_status()
        index = args.seed * 10000
        for rep in range(1 if args.pilot else args.repeats):
            cases = [
                (size, *p) for size in ("short", "cross") for p in plans(args.interrupt)
            ]
            if args.pilot:
                cases = [item for item in cases if item[-1] == 0]
            else:
                rng.shuffle(cases)
            for size, mode, change, policy, delay in cases:
                index += 1
                right = bool(rep % 2) if not args.pilot else bool(index % 2)
                row = await asyncio.wait_for(
                    trial(
                        client, images, index, size, mode, change, policy, delay, right
                    ),
                    30,
                )
                print(
                    json.dumps(
                        dict(
                            index=index,
                            rep=rep,
                            size=size,
                            mode=mode,
                            change=int(change),
                            policy=policy,
                            delay=delay,
                            right=int(right),
                            **row,
                        )
                    ),
                    flush=True,
                )


if __name__ == "__main__":
    asyncio.run(main())
