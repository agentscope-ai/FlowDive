"""Replay a stable screenshot arriving shortly before simulated speech ends."""

import asyncio
import random
from time import perf_counter as now

import smoke
from bench.wire import client, encode, fixture, log, measure, ms, observe, ping, query

LEADS = {"plain": 0, "wait": 100, "fallback": 100, "advance": 250}


async def trial(c, other, i, plan, data):
    if plan == "plain":
        result = await measure(c, i, "in75", data)
        return dict(
            **result,
            plan=plan,
            lead=0,
            wake_ms=0,
            resent=False,
            user_ms=result["done_ms"],
        )
    scope, fid = smoke.ident(), smoke.ident()
    image, right, code = data
    lead = LEADS[plan]
    start = now()
    jpeg = encode(image, 75)
    encoded = now()
    registered = asyncio.Event()
    try:
        async with asyncio.TaskGroup() as group:
            upload = group.create_task(
                observe(c, scope, fid, jpeg, start, registered, True)
            )
            await asyncio.sleep(max(0, start + lead / 1000 - now()))
            wake = now()
            if plan != "fallback" and not registered.is_set():
                try:
                    await asyncio.wait_for(registered.wait(), timeout=1.0)
                except TimeoutError:
                    pass
            resend = not registered.is_set()
            answer = await query(
                other, scope, fid, jpeg if resend else None, right, code, start
            )
        return dict(
            case=i,
            arm="lead75",
            plan=plan,
            quality=75,
            right=right,
            code=code,
            lead=lead,
            encode_ms=ms(encoded, start),
            jpeg_bytes=len(jpeg),
            wake_ms=ms(wake, start),
            resent=resend,
            obs=upload.result(),
            user_ms=round(answer["done_ms"] - ms(wake, start), 3),
            **answer,
        )
    finally:
        (
            await c.delete(
                "/scopes/" + scope, headers=smoke.headers(scope, smoke.ident())
            )
        ).raise_for_status()


async def main():
    rng = random.Random(726)
    async with client(1) as c, client(1) as other:
        for i in range(8):
            data = fixture(i)
            plans = list(LEADS)
            rng.shuffle(plans)
            for plan in plans:
                await asyncio.gather(ping(c), ping(other))
                log("lead", **await trial(c, other, i, plan, data))


if __name__ == "__main__":
    smoke.session = smoke.ident()
    asyncio.run(main())
