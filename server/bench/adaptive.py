"""Causal image prefill decisions on paired ASR timelines and private AppKit panels."""

import argparse
import asyncio
import json
import random
import shlex
from time import perf_counter as clock

import smoke
from bench import tail_plan
from bench.overlap import history, ms
from bench.pipeline import dispatch, frame, generate, prefill, until
from bench.voice_draft import TRACES, eligible
from bench.wire import client, log, ping

POLICIES = ("direct", "vision", "image", "adaptive")
SIZES = ("short", "cross")
SCENES = {
    "still": (0,),
    "settle": (0, 100, 200),
    "motion": tuple(range(0, 661, 110)),
    "surprise": (0, 550),
    "late": (0,),
}
QUIET_MS = 140
BLOCK = 2112


def select(policy, age_ms, stopped, estimate):
    if policy == "direct":
        return None
    if policy in ("image", "vision"):
        return policy
    if policy != "adaptive":
        raise ValueError("Unknown policy")
    if age_ms < QUIET_MS or stopped:
        return None
    return "image" if estimate is not None and estimate >= BLOCK else "vision"


def schedule(rep, scene):
    trace = next(
        t
        for t in map(json.loads, TRACES.read_text().splitlines())
        if t["gap"] == 0 and t["rep"] == rep
    )
    events = trace["events"]
    times = {e["kind"]: e["ms"] for e in events if e["kind"] != "partial"}
    origin = (
        times["stop"]
        if scene == "late"
        else next(
            e["ms"] for e in events if e["kind"] == "partial" and eligible(e["text"])
        )
    )
    times = {k: round(times[k] - origin, 3) for k in ("end", "stop", "final")}
    return times


def plan():
    rng = random.Random(731)
    for rep in range(3):
        arms = list(POLICIES)
        cases = [(s, k) for s in SIZES for k in SCENES]
        rng.shuffle(cases)
        rng.shuffle(arms)
        for policy in arms:
            yield rep, policy, cases


async def trial(c, panel, rep, policy, size, scene, nonce, estimate):
    from bench.mac_panel import center

    hist = history(nonce, size)
    scope = smoke.ident()
    times = schedule(rep, scene)
    changes = tail_plan.frame_times(scene, times["stop"], SCENES)
    blue = (rep + (*SCENES, *tail_plan.EXTRA).index(scene)) % 2
    automatic = policy in tail_plan.ARMS
    stop_ms = None
    used = False
    active = None
    latest = None
    jobs = []
    changed = []
    stopped = closed = False
    before = panel.target.calls
    t0 = clock()

    def elapsed():
        return ms(clock(), t0)

    async def observe(entry, mode, tail):
        nonlocal active
        start = elapsed()
        ticket = panel.ticket()
        image = frame(panel)
        entry.update(jpeg=image, ticket=ticket, reg=asyncio.Event())
        result = await prefill(
            c, scope, hist, entry["fid"], image, mode, entry["reg"], t0
        )
        jobs.append(
            dict(index=entry["idx"], mode=mode, start_ms=start, tail=tail, **result)
        )
        active = None
        maybe()

    def maybe():
        nonlocal active, used
        if closed or active is not None or latest is None or "jpeg" in latest:
            return
        tail = automatic and stopped
        if tail:
            if not tail_plan.allow(
                policy,
                used,
                changed,
                estimate is not None and estimate >= BLOCK,
                QUIET_MS,
            ):
                return
            used = True
            mode = select("adaptive", QUIET_MS, False, estimate)
        else:
            mode = select(
                "adaptive" if automatic else policy,
                elapsed() - changed[-1],
                stopped,
                estimate,
            )
        if mode:
            active = group.create_task(observe(latest, mode, tail))

    events = [(delay, "new") for delay in changes] + [
        (times["stop"], "stop"),
        (times["final"], "final"),
    ]

    async def after_quiet(entry):
        await until(t0 + (changed[entry["idx"]] + QUIET_MS) / 1000)
        if latest is entry:
            maybe()

    try:
        async with asyncio.timeout(25), asyncio.TaskGroup() as group:
            for delay, kind in sorted(events):
                await until(t0 + delay / 1000)
                if kind == "new":
                    idx = len(changed)
                    panel.reset(blue ^ ((len(changes) - 1 - idx) % 2))
                    latest = dict(idx=idx, fid=smoke.ident())
                    changed.append(elapsed())
                    if automatic and not stopped:
                        group.create_task(after_quiet(latest))
                elif kind == "stop":
                    stopped = True
                    stop_ms = elapsed()
                elif kind == "final":
                    closed = True
                    break
                maybe()
            wake = elapsed()
            ticket = panel.ticket()
            if "jpeg" in latest:
                if latest["ticket"] != ticket:
                    raise ValueError("Frame mismatch")
                jpeg = None if latest["reg"].is_set() else latest["jpeg"]
            else:
                jpeg = frame(panel)
            reply = await generate(
                c,
                scope,
                hist,
                latest["fid"],
                jpeg,
                t0,
                "用户说“请点击蓝色按钮”。仅按最新要求和当前画面操作。只输出一行 click:X,Y，X 和 Y 只能由数字组成。使用半角标点，不加空格、括号或其他文字。",
            )
            status = dispatch(panel, ticket, reply, t0 + times["final"] / 1000)
            selected = panel.target.selected
            receipt = ms(panel.target.received, t0)
            verified = status == "sent" and max(center(frame(panel), selected)) < 40
            check = elapsed()
            duplicate = dispatch(panel, ticket, reply, 0) if status == "sent" else None
        return dict(
            nonce=nonce,
            rep=rep,
            policy=policy,
            size=size,
            scene=scene,
            estimate=estimate,
            clock=times,
            changes=changed,
            observations=jobs,
            stop_ms=stop_ms,
            wake_ms=wake,
            reply=reply,
            blue=blue,
            selected=selected,
            received_ms=receipt,
            verified_ms=check,
            verified=verified,
            duplicate=duplicate,
            status=status,
            calls=panel.target.calls - before,
        )
    finally:
        (
            await c.delete(
                "/scopes/" + scope, headers=smoke.headers(scope, smoke.ident())
            )
        ).raise_for_status()


async def mark(meter, command=None):
    if command:
        meter.stdin.write((command + "\n").encode())
        await meter.stdin.drain()
    data = await asyncio.wait_for(meter.stdout.readline(), timeout=12)
    if not data:
        raise RuntimeError("Empty meter response")
    return json.loads(data)


async def main(args):
    from bench.mac_panel import Panel

    panel = Panel()
    meter = None
    try:
        if args.meter:
            meter = await asyncio.create_subprocess_exec(
                *shlex.split(args.meter),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
            )
            if not (await mark(meter))["ready"]:
                raise RuntimeError("Meter not ready")
        frame(panel)
        # Avoid reusing a socket at the service's five-second idle timeout.
        async with client(4, keepalive_expiry=3) as c:
            await asyncio.gather(*(ping(c) for _ in range(4)))
            estimate = {}
            for i, size in enumerate(SIZES):
                row = await trial(
                    c,
                    panel,
                    0,
                    "image",
                    size,
                    "still",
                    (
                        (817000 if args.pilot else 818000)
                        if args.tail
                        else (737000 if args.pilot else 748000)
                    )
                    + i,
                    None,
                )
                if not row["verified"] or row["blue"] != row["selected"]:
                    raise ValueError("Calibration click failed")
                estimate[size] = row["observations"][0]["tokens"]
                log("calibration", **row)
            nonce = 739000 if args.pilot else 741000
            if args.tail:
                nonce = 819000 if args.pilot else 812000
            runs = tail_plan.groups(SIZES, SCENES) if args.tail else plan()
            for group_index, (rep, policy, cases) in enumerate(runs):
                if args.pilot:
                    cases = (
                        [("short", "motion"), ("cross", "post"), ("cross", "double")]
                        if args.tail
                        else [("short", "motion"), ("cross", "settle")]
                    )
                if meter:
                    await mark(meter, "begin")
                for size, scene in cases:
                    row = await trial(
                        c, panel, rep, policy, size, scene, nonce, estimate[size]
                    )
                    log("sample", **row)
                    nonce += 1
                if meter:
                    log("meter", policy=policy, rep=rep, **await mark(meter, "end"))
                if args.pilot and group_index + 1 >= (
                    len(tail_plan.ARMS) if args.tail else len(POLICIES)
                ):
                    break
    finally:
        panel.close()
        if meter:
            meter.stdin.close()
            await asyncio.wait_for(meter.wait(), timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--meter",
        help="Command to open a dedicated stdin/stdout connection to gpu_window.py",
    )
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument(
        "--tail", action="store_true", help="Compare bounded post-VAD observations"
    )
    smoke.session = smoke.ident()
    asyncio.run(main(parser.parse_args()))
