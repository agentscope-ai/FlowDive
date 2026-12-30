"""Compare cross-host HTTP scheduling when the user changes the requested screen."""

import argparse
import asyncio
from contextlib import AsyncExitStack
import random
from time import perf_counter as now

import smoke
from bench.overlap import message, ms, payload
from bench.wire import (
    observe,
    client,
    encode,
    events,
    fixture,
    log,
    ping,
    query,
    request,
)

PLANS = {"one": 1, "new_first": 2, "cancel_first": 2, "pool": 3, "reserved": 2}


WITH_OBSERVE = {"three_cancel": 3, "three_new": 3, "four": 4}


class Prior:
    def __init__(self):
        self.rid = smoke.ident()
        self.first = asyncio.Event()
        self.active = True
        self.fragments = 0
        self.late = 0
        self.ended = None
        self.done = False

    async def produce(self, c, scope, jpeg):
        content = message(smoke.ident(), jpeg)
        content["content"][1]["text"] = (
            "先写绿色按钮的颜色和 RUN CODE，然后按顺序写出从 1 到 200 的整数，每个数字之间加一个空格，不得省略。"
        )
        req, trace = request(
            c,
            scope,
            "/v1/chat/completions",
            self.rid,
            json=payload(
                [dict(role="system", content="请按要求逐项回答。"), content], limit=192
            ),
        )
        async for part in events(c, req, allow_cancel=True):
            if part is None:
                self.done = True
                continue
            for choice in part["choices"]:
                if choice["delta"].get("content"):
                    self.fragments += 1
                    if not self.active:
                        self.late += 1
                        continue
                    self.first.set()
        self.ended = now()
        if not self.first.is_set():
            raise ValueError("Old stream gave no content")
        return trace["opened"]


async def revoke(c, scope, rid, t0):
    url = "/requests/" + rid
    marks = {"opened": False}

    async def trace(name, info):
        if name.endswith("connect_tcp.started"):
            marks["opened"] = True
        if name.endswith("send_request_headers.complete"):
            marks["sent"] = now()

    resp = await c.request(
        "DELETE",
        url,
        headers=smoke.headers(scope, smoke.ident()),
        extensions={"trace": trace},
    )
    ack = now()
    resp.raise_for_status()
    data = resp.json()
    if data["request_id"] != rid or data["state"] not in (
        "cancel_requested",
        "cancelled",
        "finished",
    ):
        raise ValueError("Unexpected cancellation response")
    return dict(
        cancel_sent_ms=ms(marks["sent"], t0),
        ack_ms=ms(ack, t0),
        cancel_new=marks["opened"],
        ack_state=data["state"],
        status=resp.status_code,
    )


async def trial(i, plan):
    occupied = plan in WITH_OBSERVE
    slots = WITH_OBSERVE[plan] if occupied else PLANS[plan]
    image, right, code = fixture(i)
    old_image, old_right, _ = fixture(i ^ 1)
    if old_right == right:
        raise ValueError("Expected opposite buttons")
    old_jpeg = encode(old_image, 75)
    extra = encode(fixture(i + 8)[0], 75) if occupied else None
    scope = smoke.ident()
    prior = Prior()
    async with AsyncExitStack() as stack:
        c = await stack.enter_async_context(client(slots))
        ctrl = await stack.enter_async_context(client(1)) if plan == "reserved" else c
        warmups = [ping(c) for _ in range(slots)]
        if ctrl is not c:
            warmups.append(ping(ctrl))
        await asyncio.gather(*warmups)
        try:
            async with asyncio.TaskGroup() as group:
                previous = group.create_task(prior.produce(c, scope, old_jpeg))
                await asyncio.wait_for(prior.first.wait(), timeout=20)
                if occupied:
                    seen = asyncio.Event()
                    start = now()
                    background = group.create_task(
                        observe(c, scope, smoke.ident(), extra, start, seen, True)
                    )
                    await asyncio.sleep(0.03)
                    if seen.is_set() or background.done():
                        raise ValueError("Expected in-flight image registration")
                if prior.ended is not None or prior.done:
                    raise ValueError("Old stream already finished")
                t0 = now()
                prior.active = False

                async def fresh():
                    # Keep JPEG work off the control task.
                    jpeg = await asyncio.to_thread(encode, image, 75)
                    return await query(c, scope, smoke.ident(), jpeg, right, code, t0)

                if plan in ("new_first", "three_new"):
                    # This arm queues the new upload first on the last available connection.
                    jpeg = await asyncio.to_thread(encode, image, 75)
                    new = group.create_task(
                        query(c, scope, smoke.ident(), jpeg, right, code, t0)
                    )
                    await asyncio.sleep(0)
                    deletion = group.create_task(revoke(ctrl, scope, prior.rid, t0))
                else:
                    deletion = group.create_task(revoke(ctrl, scope, prior.rid, t0))
                    new = group.create_task(fresh())
            confirm = await ctrl.delete(
                "/requests/" + prior.rid, headers=smoke.headers(scope, smoke.ident())
            )
            confirm.raise_for_status()
            state = confirm.json()["state"]
            if state not in ("cancelled", "finished") or (
                not prior.done and state != "cancelled"
            ):
                raise ValueError("Unsettled old stream")
            return dict(
                case=i,
                plan=plan,
                right=right,
                code=code,
                old_new=previous.result(),
                old_end_ms=ms(prior.ended, t0),
                old_done=prior.done,
                fragments=prior.fragments,
                ignored=prior.late,
                state=state,
                **(
                    dict(background=background.result(), before_ms=ms(t0, start))
                    if occupied
                    else {}
                ),
                **deletion.result(),
                **new.result(),
            )
        finally:
            (
                await c.delete(
                    "/scopes/" + scope, headers=smoke.headers(scope, smoke.ident())
                )
            ).raise_for_status()


async def main(pilot, occupied):
    rng = random.Random(725)
    for i in range(1 if pilot else 8):
        plans = list(WITH_OBSERVE if occupied else PLANS)
        rng.shuffle(plans)
        for plan in plans:
            log("occupied" if occupied else "interrupt", **await trial(i, plan))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", action="store_true")
    smoke.session = smoke.ident()
    parser.add_argument("--occupied", action="store_true")
    args = parser.parse_args()
    asyncio.run(main(args.pilot, args.occupied))
