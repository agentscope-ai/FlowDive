"""AppKit offscreen action chains. Never dispatch to the desktop."""

import argparse
import asyncio
import random
from time import perf_counter as now

import smoke
from bench.overlap import message, ms, payload
from bench.wire import client, events, log, ping, request

ORDERS = ((0, 1, 0, 0), (1, 0, 1, 1), (0, 0, 1, 0), (1, 1, 0, 1))
MODES = {
    "instant": ("legacy", "direct", "register"),
    "gated": ("direct", "capture", "vision", "image", "predict"),
    "swap": ("direct", "image", "predict", "replace"),
}
SYSTEM = "在最新一张截图里点击蓝色按钮。只有左右两个按钮，中心分别为(320,368)和(960,368)。每步只输出 click:x,y，把 x,y 换成实际中心坐标。"
PROMPT = "本轮请只看这张新图，找到蓝色按钮。只输出一条点击指令，不加其他文字。"


def frame(panel, legacy=False):
    if legacy:
        return panel.frame()
    from bench.mac_panel import A, objc

    if panel.window.isVisible():
        raise ValueError("Visible panel")
    with objc.autorelease_pool():
        rep = A.NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
            None, 1280, 736, 8, 4, True, False, A.NSCalibratedRGBColorSpace, 0, 0
        )
        rep.setSize_((1280, 736))
        panel.view.cacheDisplayInRect_toBitmapImageRep_(panel.view.bounds(), rep)
        return bytes(
            rep.representationUsingType_properties_(
                A.NSBitmapImageFileTypeJPEG, {A.NSImageCompressionFactor: 0.75}
            )
        )


def current(fid, jpeg, prompt=PROMPT, *, before_image=None):
    part = message(fid, jpeg)
    part["content"][1]["text"] = prompt
    if before_image is not None:
        part["content"].insert(0, dict(type="text", text=before_image))
    return part


async def generate(
    c, scope, history, fid, jpeg, t0, prompt=PROMPT, *, before_image=None
):
    start = now()
    req, marks = request(
        c,
        scope,
        "/v1/chat/completions",
        smoke.ident(),
        json=payload(history + [current(fid, jpeg, prompt, before_image=before_image)]),
    )
    answer = ""
    first = last = finish = done = usage = stop = None
    async for part in events(c, req):
        if part is None:
            done = now()
            continue
        usage = part.get("usage") or usage
        for choice in part["choices"]:
            text = choice["delta"].get("content") or ""
            if text:
                answer += text
                last = now()
                first = first or last
            if choice["finish_reason"]:
                finish = now()
                stop = choice["finish_reason"]
    if not all((first, last, finish, done, usage, stop)):
        raise ValueError("Incomplete generation")
    return dict(
        answer=answer.strip(),
        stop=stop,
        inline=jpeg is not None,
        opened=marks["opened"],
        sent_ms=ms(start, t0),
        first_ms=ms(first, t0),
        last_ms=ms(last, t0),
        finish_ms=ms(finish, t0),
        done_ms=ms(done, t0),
        tokens=usage["prompt_tokens"],
        cached=usage["prompt_tokens_details"]["cached_tokens"],
        size=int(req.headers["content-length"]),
    )


async def prefill(c, scope, history, fid, jpeg, mode, reg, t0):
    import json

    meta = dict(model=smoke.MODEL, frame_id=fid, prefill="none")
    if mode == "image":
        meta.update(prefill="image_end", messages=history, reasoning_effort="none")
    rid = smoke.ident()
    req, _ = request(
        c,
        scope,
        "/observe",
        rid,
        files={
            "meta": (None, json.dumps(meta), "application/json"),
            "frame": ("frame.jpg", jpeg, "image/jpeg"),
        },
    )
    registered = complete = done = None
    async for part in events(c, req):
        if part is None:
            done = now()
        elif part["request_id"] != rid:
            raise ValueError("Wrong prefill response")
        elif part["event"] == "frame_registered" and part["frame_id"] == fid:
            registered = now()
            reg.set()
        elif part["event"] == "completed":
            complete = part
    if not (registered and complete and done):
        raise ValueError("Missing frame registration")
    return dict(
        reg_ms=ms(registered, t0),
        done_ms=ms(done, t0),
        tokens=complete["prefix_tokens"],
        cached=complete["cached_tokens"],
        size=int(req.headers["content-length"]),
    )


def dispatch(panel, ticket, reply, deadline, *, active=True):
    if not active:
        return "revoked"
    if now() < deadline:
        return "early"
    if ticket != panel.ticket():
        return "stale"
    return panel.fire(reply["answer"], reply["stop"], ticket)


async def until(t):
    if t > now():
        await asyncio.sleep(max(0, t - now()))


async def step(c, panel, scope, history, kind, mode, index, blue, prev):
    from bench.mac_panel import center

    changed = kind == "swap" and index in (1, 3)
    panel.reset(1 - blue if changed else blue)
    t0 = now()
    deadline = t0 + (0 if kind == "instant" else 0.25)
    legacy = mode == "legacy"
    ticket = panel.ticket()
    fid = smoke.ident()
    if mode in ("legacy", "direct"):
        if changed:
            await until(t0 + 0.1)
            panel.reset(blue)
        await until(deadline)
        ticket = panel.ticket()
    start = now()
    jpeg = frame(panel, legacy)
    captured = now()
    warm = prediction = replacement = stale = None
    reg = asyncio.Event()
    async with asyncio.TaskGroup() as group:
        if mode in ("vision", "image", "register"):
            warm = group.create_task(
                prefill(c, scope, history, fid, jpeg, mode, reg, t0)
            )
            if mode == "register":
                await reg.wait()
        if mode in ("predict", "replace"):
            prediction = group.create_task(generate(c, scope, history, fid, jpeg, t0))
        if changed and mode != "direct":
            await until(t0 + 0.1)
            panel.reset(blue)
        if mode != "replace":
            await until(deadline)
        invalid = ticket != panel.ticket()
        if invalid:
            ticket = panel.ticket()
            fid = smoke.ident()
            jpeg = frame(panel, legacy)
            if mode == "replace":
                replacement = group.create_task(
                    generate(c, scope, history, fid, jpeg, t0)
                )
        await until(deadline)
        if replacement:
            reply = await replacement
        elif prediction and not invalid:
            reply = await prediction
        else:
            reply = await generate(
                c,
                scope,
                history,
                fid,
                jpeg if invalid or not reg.is_set() else None,
                t0,
            )
        status = dispatch(panel, ticket, reply, deadline)
        if status != "sent":
            raise RuntimeError(f"Panel dispatch rejected: {status}")
        received = panel.target.received
        selected = panel.target.selected
        repeated = dispatch(panel, ticket, reply, deadline)
        effect = frame(panel, legacy)
        marked = max(center(effect, selected)) < 40
        confirmed = now()
        if prediction and invalid:
            stale = await prediction
    released = now()
    obs = warm.result() if warm else None
    history.extend(
        [current(fid, None), dict(role="assistant", content=reply["answer"])]
    )
    return dict(
        index=index,
        blue=blue,
        actual=selected,
        verified=marked,
        correct=marked and blue == selected,
        repeated=repeated,
        invalid=invalid,
        stale=stale,
        observation=obs,
        reply=reply,
        bytes=len(jpeg),
        capture_ms=ms(captured, start),
        start_ms=ms(start, t0),
        click_ms=ms(received, t0),
        gap_ms=ms(received, prev) if prev else None,
        confirm_ms=ms(confirmed, t0),
        release_ms=ms(released, t0),
    ), received


async def chain(c, panel, rep, kind, mode, nonce):
    scope = smoke.ident()
    hist = [dict(role="system", content=f"场景{nonce:05d}。" + SYSTEM)]
    await asyncio.gather(ping(c), ping(c), ping(c), ping(c))
    prev = None
    rows = []
    start = now()
    try:
        for i, blue in enumerate(ORDERS[rep]):
            row, prev = await step(c, panel, scope, hist, kind, mode, i, blue, prev)
            rows.append(row)
            if not row["correct"]:
                break
        return dict(
            rep=rep,
            scene=kind,
            mode=mode,
            nonce=nonce,
            steps=rows,
            ok=len(rows) == 4 and all(r["correct"] for r in rows),
            total_ms=ms(now(), start),
        )
    finally:
        (
            await c.delete(
                "/scopes/" + scope, headers=smoke.headers(scope, smoke.ident())
            )
        ).raise_for_status()


async def main(pilot):
    from bench.mac_panel import Panel

    panel = Panel()
    try:
        for i in range(3):
            panel.reset(i % 2)
            frame(panel, True)
            frame(panel)
        rng = random.Random(911)
        async with client(4) as c:
            for rep in range(1 if pilot else len(ORDERS)):
                cases = [(k, m) for k, modes in MODES.items() for m in modes]
                rng.shuffle(cases)
                for i, (kind, mode) in enumerate(cases):
                    result = await chain(
                        c,
                        panel,
                        rep,
                        kind,
                        mode,
                        (10000 if pilot else 20000) + 100 * rep + i,
                    )
                    log("chain", **result)
    finally:
        panel.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", action="store_true")
    smoke.session = smoke.ident()
    asyncio.run(main(parser.parse_args().pilot))
