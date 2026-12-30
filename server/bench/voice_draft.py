"""Replay a fixed synthetic ASR timeline with real inference and offscreen controls."""

import argparse
import asyncio
import json
from pathlib import Path
import random
from time import perf_counter as clock

import smoke
from bench.overlap import history, ms
from bench.pipeline import dispatch, frame, generate, prefill, until
from bench.wire import client, log, ping

TRACES = Path(__file__).resolve().parents[1] / "docs/draft-asr.jsonl"
MODES = ("final", "draft", "guard")


def normalize(text):
    return text.strip().removesuffix("。")


def eligible(text):
    # A deliberately small trigger for the fixed Chinese button utterances.
    return text.endswith("。") and sum("\u4e00" <= ch <= "\u9fff" for ch in text) >= 6


def plan(path):
    traces = [json.loads(line) for line in path.read_text().splitlines()]
    expected = {(r, g) for r in range(3) for g in (0, 200, 500, 700)}
    if (
        len(traces) != len(expected)
        or {(t["rep"], t["gap"]) for t in traces} != expected
    ):
        raise ValueError("Incomplete ASR recordings")
    rng = random.Random(424)
    cases = []
    for t in traces:
        for scene in ["single", "swap"] if not t["gap"] else ["correction"]:
            modes = list(MODES)
            rng.shuffle(modes)
            cases.extend((t, scene, mode) for mode in modes)
    return cases


async def replay(c, panel, scope, trace, scene, mode, nonce):
    from bench.mac_panel import center

    events = trace["events"]
    base = events[0]["ms"]
    timeline = [(e["ms"] - base, e["kind"], e.get("text", "")) for e in events]
    if scene == "swap":
        timeline.append((1700, "swap", ""))
        timeline.sort(key=lambda e: e[0])
    before = panel.target.calls
    blue = trace["rep"] % 2
    rows, jobs, onsets, ends = [], [], [], []
    t0 = clock()

    def elapsed():
        return ms(clock(), t0)

    def snapshot():
        return panel.ticket(), smoke.ident(), frame(panel)

    async def infer(h, obs, reg, text):
        ticket, fid, jpeg = obs
        prompt = f"用户说“{normalize(text)}”。仅按最新要求和当前画面操作。只输出一行 click:X,Y，X 和 Y 只能由数字组成。使用半角标点，不加空格、括号或其他文字。"
        return await generate(
            c, scope, h, fid, None if reg.is_set() else jpeg, t0, prompt
        )

    async def finish(i, at):
        row = rows[i]
        h, obs, reg, warm, draft = jobs[i]
        row.update(status="superseded", use=False)
        if len(onsets) != row["voice"]:
            return
        if obs[0] != panel.ticket():
            obs = snapshot()
            reg = asyncio.Event()
            row["refresh_ms"] = elapsed()
        elif (
            draft is not None
            and normalize(row["partial"]) == normalize(row["final"])
            and not row["revised"]
        ):
            row["use"] = True
        if row["use"]:
            reply = await draft
            if mode == "guard":
                await until(at + 0.2)
        else:
            reply = await infer(h, obs, reg, row["final"])
            row["direct"] = reply
        row["check_ms"] = elapsed()
        if len(onsets) != row["voice"] or len(rows) != i + 1:
            return
        status = dispatch(panel, obs[0], reply, at)
        row["status"] = status
        if status != "sent":
            return
        side = panel.target.selected
        row.update(
            receipt_ms=ms(panel.target.received, t0),
            side=side,
            blue=panel.blue,
            duplicate=dispatch(panel, obs[0], reply, at),
            pixel=max(center(frame(panel), side)),
            verified_ms=elapsed(),
        )
        if row["duplicate"] != "stale" or row["pixel"] >= 40:
            raise ValueError("Unconfirmed or duplicate callback")

    async with asyncio.timeout(25), asyncio.TaskGroup() as group:
        jitter = []
        for delay, kind, text in timeline:
            await until(t0 + delay / 1000)
            at = clock()
            when = ms(at, t0)
            jitter.append(when - delay)
            if kind == "onset":
                onsets.append(when)
            elif kind == "end":
                ends.append(when)
            elif kind == "swap":
                panel.reset(1 - blue)
            elif kind == "start":
                panel.reset(blue)
                h = history(nonce * 10 + len(rows), "short")
                obs = snapshot()
                reg = asyncio.Event()
                warm = group.create_task(
                    prefill(c, scope, h, obs[1], obs[2], "image", reg, t0)
                )
                rows.append(dict(start_ms=when, voice=len(onsets), revised=False))
                jobs.append([h, obs, reg, warm, None])
            elif kind == "partial" and mode != "final":
                row = rows[-1]
                h, obs, reg, _, draft = jobs[-1]
                if draft is not None:
                    if normalize(text) != normalize(row["partial"]):
                        row["revised"] = True
                elif (
                    eligible(text)
                    and "final" not in row
                    and len(onsets) == row["voice"]
                    and obs[0] == panel.ticket()
                ):
                    row.update(partial=text, partial_ms=when)
                    jobs[-1][-1] = group.create_task(infer(h, obs, reg, text))
            elif kind == "final":
                if not ends or "final" in rows[-1]:
                    raise ValueError("Unexpected final")
                rows[-1].update(final=text, final_ms=when, end_ms=ends[-1])
                group.create_task(finish(len(rows) - 1, at))
    for row, job in zip(rows, jobs, strict=True):
        row["warm"] = job[3].result()
        if job[-1] is not None:
            row["candidate"] = job[-1].result()
    return dict(
        turns=rows,
        onsets=onsets,
        ends=ends,
        calls=panel.target.calls - before,
        jitter_ms=round(max(jitter), 3),
    )


async def main(args):
    from bench.mac_panel import Panel

    cases = plan(args.traces)
    if args.pilot:
        cases = [next(x for x in cases if x[1] == "single" and x[2] == "draft")]
    panel = Panel()
    try:
        frame(panel)
        async with client(4) as c:
            await asyncio.gather(*(ping(c) for _ in range(4)))
            for j, (trace, scene, mode) in enumerate(cases):
                scope = smoke.ident()
                nonce = (425000 if args.pilot else 424000) + j
                case = dict(
                    rep=trace["rep"],
                    gap=trace["gap"],
                    scene=scene,
                    mode=mode,
                    nonce=nonce,
                )
                try:
                    result = await replay(c, panel, scope, trace, scene, mode, nonce)
                    log("draft", **case, **result)
                except Exception as exc:
                    log("failure", **case, error=type(exc).__name__)
                    raise
                finally:
                    (
                        await c.delete(
                            "/scopes/" + scope,
                            headers=smoke.headers(scope, smoke.ident()),
                        )
                    ).raise_for_status()
    finally:
        panel.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot", action="store_true")
    p.add_argument("--traces", type=Path, default=TRACES)
    smoke.session = smoke.ident()
    asyncio.run(main(p.parse_args()))
