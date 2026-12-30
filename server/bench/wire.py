"""Mac to H20 transport replay. Generated fixtures only, no desktop actions."""

import argparse
import asyncio
from io import BytesIO
import json
import os
import random
from time import perf_counter as now

import httpx
from PIL import Image, ImageDraw, ImageFont

import smoke
from bench.overlap import message, ms, payload, judge

PATHS = (
    "in55",
    "in75",
    "in90",
    "fresh75",
    "ready55",
    "ready75",
    "ready90",
    "early75",
    "cut75",
)
FONT = "/System/Library/Fonts/Menlo.ttc"


def log(kind, **values):
    print(json.dumps(dict(kind=kind, **values), ensure_ascii=False), flush=True)


def client(slots=3, *, keepalive_expiry=20):
    return httpx.AsyncClient(
        base_url="http://127.0.0.1:" + os.environ["PORT"],
        trust_env=False,
        timeout=45,
        headers={"Authorization": "Bearer " + os.environ["VLLM_API_KEY"]},
        limits=httpx.Limits(
            max_connections=slots,
            max_keepalive_connections=slots,
            keepalive_expiry=keepalive_expiry,
        ),
    )


def fixture(i):
    rng = random.Random(1654 + i)
    right = (i // 2 + i) % 2
    code = str(rng.randrange(1000, 10000))
    image = Image.new("RGB", (1280, 736), "#f0f3fa")
    if i % 2:
        # High-frequency background stresses upload size. No camera input.
        noise = Image.frombytes("L", image.size, rng.randbytes(1280 * 736)).convert(
            "RGB"
        )
        image = Image.blend(image, noise, 0.35)
    draw = ImageDraw.Draw(image)
    small = ImageFont.truetype(FONT, 13)
    label = ImageFont.truetype(FONT, 18)
    large = ImageFont.truetype(FONT, 25)
    draw.rectangle((0, 0, 1280, 53), fill="#192b44")
    draw.text((40, 15), "FLOWDIVE    /    ORDER REVIEW", fill="white", font=label)
    for y in range(70, 730, 22):
        if 170 < y < 504:
            continue
        for x in range(30, 1240, 238):
            draw.text(
                (x, y),
                f"Item {rng.randrange(100, 1000)}     {rng.randrange(1000, 9000)}.{rng.randrange(10, 99)}",
                fill="#33435b",
                font=small,
            )
    draw.rounded_rectangle(
        (85, 177, 1195, 498), 22, fill="white", outline="#b5bfcd", width=2
    )
    draw.text((640, 220), "RUN CODE  " + code, anchor="mm", font=label, fill="#102339")
    for j, x in enumerate((320, 960)):
        draw.rounded_rectangle(
            (x - 150, 268, x + 150, 468),
            32,
            fill="#12b561" if j == right else "#e3434c",
        )
        draw.text((x, 368), "SELECT", anchor="mm", font=large, fill="white")
    return image, right, code


def encode(image, quality):
    data = BytesIO()
    image.save(data, format="JPEG", quality=quality, subsampling=2, optimize=False)
    return data.getvalue()


def target(fid, jpeg):
    part = message(fid, jpeg)
    part["content"][1]["text"] = (
        "只看本轮图。选择绿色按钮，再读出上方 RUN CODE 的四位数字。"
    )
    return payload(
        [
            dict(
                role="system",
                content="左右两个按钮中心坐标分别为(320,368)与(960,368)。只输出 click:x,y|四位数字。不要解释。",
            ),
            part,
        ]
    )


def verdict(answer, stop, right, code):
    coord, _, digits = answer.partition("|")
    return dict(
        button=judge(coord, stop, right), digits=digits == code and stop == "stop"
    )


def request(c, scope, path, rid, **kwargs):
    marks = {"opened": False}

    async def trace(name, info):
        if name.endswith("connect_tcp.started"):
            marks["opened"] = True
        if name.endswith("send_request_body.complete"):
            marks["sent"] = now()

    req = c.build_request(
        "POST",
        path,
        headers=smoke.headers(scope, rid),
        extensions={"trace": trace},
        **kwargs,
    )
    return req, marks


async def events(c, req, allow_cancel=False, drain=True):
    res = await c.send(req, stream=True)
    try:
        res.raise_for_status()
        ended = False
        async for line in res.aiter_lines():
            if not line.startswith("data: "):
                continue
            if ended:
                raise ValueError("Unexpected event after DONE")
            if line == "data: [DONE]":
                ended = True
                yield None
                if not drain:
                    return
                continue
            item = json.loads(line[6:])
            if "error" in item:
                raise ValueError("Engine SSE error")
            yield item
        if not ended and not allow_cancel:
            raise ValueError("Missing end of stream")
    finally:
        await res.aclose()


async def query(c, scope, fid, jpeg, right, code, t0):
    start = now()
    req, marks = request(
        c, scope, "/v1/chat/completions", smoke.ident(), json=target(fid, jpeg)
    )
    built = now()
    answer = ""
    first = done = usage = stop = None
    async for chunk in events(c, req):
        if chunk is None:
            done = now()
            continue
        usage = chunk.get("usage") or usage
        for choice in chunk["choices"]:
            answer += choice["delta"].get("content") or ""
            if answer and first is None:
                first = now()
            stop = choice.get("finish_reason") or stop
    if not (done and usage and stop and first):
        raise ValueError("Incomplete generation")
    answer = answer.strip()
    return dict(
        answer=answer,
        stop=stop,
        **verdict(answer, stop, right, code),
        chat_bytes=int(req.headers["Content-Length"]),
        chat_new=marks["opened"],
        start_ms=ms(start, t0),
        build_ms=ms(built, start),
        sent_ms=ms(marks["sent"], t0),
        first_ms=ms(first, t0),
        done_ms=ms(done, t0),
        chat_ms=ms(done, start),
        tokens=usage["prompt_tokens"],
        cached=usage["prompt_tokens_details"]["cached_tokens"],
    )


async def observe(c, scope, fid, jpeg, t0, registered, drain):
    rid = smoke.ident()
    meta = dict(model=smoke.MODEL, frame_id=fid, prefill="none")
    files = {
        "meta": (None, json.dumps(meta), "application/json"),
        "frame": ("screen.jpg", jpeg, "image/jpeg"),
    }
    req, marks = request(c, scope, "/observe", rid, files=files)
    reg = complete = done = None
    async for chunk in events(c, req, drain=drain):
        if chunk is None:
            done = now()
        elif chunk["request_id"] != rid:
            raise ValueError("Wrong registration request")
        elif chunk["event"] == "frame_registered" and chunk["frame_id"] == fid:
            reg = now()
            registered.set()
        elif chunk["event"] == "completed":
            complete = chunk
    if not (reg and complete and done):
        raise ValueError("Missing observation event")
    return dict(
        upload_bytes=int(req.headers["Content-Length"]),
        upload_new=marks["opened"],
        upload_sent_ms=ms(marks["sent"], t0),
        registered_ms=ms(reg, t0),
        ready_ms=ms(done, t0),
        engine_ms=complete["elapsed_ms"],
        vision=complete["vision_source"],
    )


async def measure(c, case, arm, data, second=None):
    image, right, code = data
    fid, scope = smoke.ident(), smoke.ident()
    q = int(arm[-2:])
    t0 = now()
    jpeg = encode(image, q)
    encoded = now()
    obs = None
    try:
        if arm.startswith(("ready", "early", "cut")):
            reg = asyncio.Event()
            async with asyncio.TaskGroup() as group:
                upload = group.create_task(
                    observe(c, scope, fid, jpeg, t0, reg, arm != "cut75")
                )
                if arm.startswith("early"):
                    await reg.wait()
                else:
                    await upload
                chat = await query(
                    second if arm == "early75" else c, scope, fid, None, right, code, t0
                )
            obs = upload.result()
        else:
            chat = await query(c, scope, fid, jpeg, right, code, t0)
        return dict(
            case=case,
            arm=arm,
            right=right,
            code=code,
            quality=q,
            encode_ms=ms(encoded, t0),
            jpeg_bytes=len(jpeg),
            obs=obs,
            **chat,
        )
    finally:
        (
            await c.delete(
                "/scopes/" + scope, headers=smoke.headers(scope, smoke.ident())
            )
        ).raise_for_status()


async def ping(c):
    start = now()
    r = await c.get("/health")
    elapsed = ms(now(), start)
    r.raise_for_status()
    return elapsed


async def replay(pilot):
    rng = random.Random(724)
    async with client(1) as c, client(1) as second:
        await ping(c)
        for rep in range(2 if pilot else 12):
            methods = ["keep", "fresh"]
            rng.shuffle(methods)
            for mode in methods:
                if mode == "keep":
                    elapsed = await ping(c)
                else:
                    async with client() as cold:
                        elapsed = await ping(cold)
                log("health", rep=rep, mode=mode, ms=elapsed)
        for i in range(2 if pilot else 8):
            data = fixture(i)
            arms = list(PATHS)
            rng.shuffle(arms)
            for arm in arms:
                if arm == "early75":
                    await ping(second)
                await ping(c)
                if arm == "fresh75":
                    async with client() as cold:
                        item = await measure(cold, i, arm, data)
                else:
                    item = await measure(c, i, arm, data, second)
                log("frame", **item)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", action="store_true")
    smoke.session = smoke.ident()
    asyncio.run(replay(parser.parse_args().pilot))
