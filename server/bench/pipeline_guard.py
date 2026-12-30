"""Exercise post-generation checks only on the synthetic AppKit panel."""

import asyncio
import random
from time import perf_counter as now

import smoke
from bench.overlap import ms
from bench.pipeline import SYSTEM, dispatch, frame, generate, until
from bench.wire import client, log, ping

GUARDS = ("release", "swap", "focus", "pause")


async def trial(c, panel, case, rep):
    from bench.mac_panel import center

    scope = smoke.ident()
    try:
        blue = rep % 2
        panel.reset(blue)
        ticket = panel.ticket()
        before = frame(panel)
        calls = panel.target.calls
        t0 = now()
        reply = await generate(
            c, scope, [dict(role="system", content=SYSTEM)], smoke.ident(), before, t0
        )
        ready = now()
        # Explicitly delay permission after a complete response. No desktop dispatch.
        deadline = ready + 0.1
        early = dispatch(panel, ticket, reply, deadline)
        if early != "early" or panel.target.calls != calls:
            raise ValueError("Dispatch before release")
        if case == "swap":
            panel.reset(1 - blue)
        elif case == "focus":
            if not panel.window.makeFirstResponder_(panel.buttons[1]):
                raise ValueError("Cannot change focused control")
        active = case != "pause"
        await until(deadline)
        same_ticket = ticket == panel.ticket()
        same_pixels = before == frame(panel)
        decision = dispatch(panel, ticket, reply, deadline, active=active)
        checked = now()
        callback_count = panel.target.calls - calls
        selected = panel.target.selected
        marked = False
        if callback_count:
            marked = max(center(frame(panel), selected)) < 40
        if case != "release" and callback_count:
            raise ValueError("Obsolete callback")
        return dict(
            rep=rep,
            case=case,
            blue=blue,
            reply=reply,
            early=early,
            decision=decision,
            same_ticket=same_ticket,
            same_pixels=same_pixels,
            callbacks=callback_count,
            selected=selected,
            marked=marked,
            hold_ms=ms(checked, ready),
        )
    finally:
        (
            await c.delete(
                "/scopes/" + scope, headers=smoke.headers(scope, smoke.ident())
            )
        ).raise_for_status()


async def main():
    from bench.mac_panel import Panel

    panel = Panel()
    rng = random.Random(912)
    try:
        async with client(4) as c:
            await ping(c)
            for rep in range(4):
                cases = list(GUARDS)
                rng.shuffle(cases)
                for case in cases:
                    log("guard", **await trial(c, panel, case, rep))
    finally:
        panel.close()


if __name__ == "__main__":
    smoke.session = smoke.ident()
    asyncio.run(main())
