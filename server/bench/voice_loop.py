"""Use a continuous synthetic ASR stream, two offscreen actions and PCM receipts."""

import argparse
import asyncio
import os
from pathlib import Path
import random
from time import perf_counter as clock

from dotenv import dotenv_values

import smoke
from bench.barge import Buffer
from bench.mac_panel import Panel, center
from bench.overlap import history, ms
from bench.pipeline import current, dispatch, frame, generate, prefill
from bench.speech_probe import Voice, fixture, listen, tts
from bench.wire import client, log, ping


class Monitor(Voice):
    def __init__(self, interrupt):
        super().__init__()
        self.interrupt = interrupt

    def frame(self, chunk):
        count = len(self.starts)
        super().frame(chunk)
        if count == 1 and len(self.starts) == 2:
            self.interrupt("local")


async def run(c, panel, pcm, scope, rep, policy, nonce):
    sides = (rep % 2, (rep % 2) ^ (rep // 2))
    panel.reset(sides[0])
    before = panel.target.calls
    hist = history(nonce, "short")
    gate = asyncio.Event()
    turns, jobs, queues = [], [], []
    t0 = clock()

    def interrupt(source):
        if policy == source and queues:
            queues[0].cut(clock())

    voice = Monitor(interrupt)

    def event(kind, text):
        at = clock()
        if kind == "start":
            i = len(turns)
            if i == 1:
                interrupt("vad")
            if i >= 2 or (i and not gate.is_set()):
                raise ValueError("Unexpected VAD segment")
            ticket = panel.ticket()
            fid, reg = smoke.ident(), asyncio.Event()
            image = frame(panel)
            turns.append(
                dict(
                    vad_ms=ms(at, t0),
                    capture_ms=ms(clock(), t0),
                    partial=0,
                    blue=sides[i],
                )
            )
            warm = group.create_task(
                prefill(c, scope, hist.copy(), fid, image, "image", reg, t0)
            )
            jobs.append((ticket, fid, reg, image, warm))
        elif kind == "stop":
            turns[-1]["stop_ms"] = ms(at, t0)
        elif kind == "partial":
            turns[-1]["partial"] += 1
        elif kind == "final":
            row = turns[-1]
            if "final_ms" in row or "stop_ms" not in row:
                raise ValueError("Unexpected final")
            row.update(final_ms=ms(at, t0), text=text)
            group.create_task(act(len(turns) - 1, row, text))

    async def act(i, row, text):
        ticket, fid, reg, image, _warm = jobs[i]
        prompt = f"用户说“{text}”。仅按最新要求和当前画面操作。只输出一行 click:X,Y，X 和 Y 只能由数字组成。使用半角标点，不加空格、括号或其他文字。"
        reply = await generate(
            c, scope, hist, fid, None if reg.is_set() else image, t0, prompt
        )
        row["reply"] = reply
        if len(voice.starts) != i + 1 or len(turns) != i + 1:
            raise ValueError("Superseded action")
        if dispatch(panel, ticket, reply, 0) != "sent":
            raise ValueError("Dispatch rejected")
        selected = panel.target.selected
        color = center(frame(panel), selected)
        row.update(
            receipt_ms=ms(panel.target.received, t0),
            verified_ms=ms(clock(), t0),
            selected=selected,
            pixel=max(color),
            duplicate=dispatch(panel, ticket, reply, 0),
        )
        if (
            selected != (sides[i] ^ i)
            or row["pixel"] >= 40
            or row["duplicate"] != "stale"
            or panel.target.calls != before + i + 1
        ):
            raise ValueError("Unverified action")
        hist.extend(
            [
                current(fid, None, prompt),
                dict(role="assistant", content=reply["answer"]),
            ]
        )
        if i == 0:
            panel.reset(sides[1])
        queue = Buffer()
        queues.append(queue)

        def sink(size):
            accepted = queue.append(size)
            if accepted and i == 0 and policy != "drain":
                gate.set()
            return accepted

        await tts(i == 0, sink)
        if not queue.first:
            raise ValueError("No PCM")
        if i == 0 and policy == "drain":
            await asyncio.sleep(max(0, queue.until - clock()) + 0.08)
            gate.set()

    async with asyncio.timeout(35), asyncio.TaskGroup() as group:
        await listen(pcm, voice, event, next_segment=gate)
    if not (len(turns) == len(queues) == len(voice.starts) == 2):
        raise ValueError("Expected two turns")
    for i, (row, q) in enumerate(zip(turns, queues)):
        row.update(
            onset_ms=ms(voice.starts[i], t0),
            end_ms=ms(voice.ends[i], t0),
            warm=jobs[i][-1].result(),
            tts_ms=ms(q.start, t0),
            pcm_ms=ms(q.first, t0),
            cut_ms=ms(q.stop, t0),
            until_ms=ms(q.until, t0),
            queued_ms=q.remaining,
            packets=q.packets,
            rejected=q.rejected,
        )
    return dict(turns=turns, calls=panel.target.calls - before)


async def main(args):
    if args.env_file:
        os.environ["DASHSCOPE_API_KEY"] = dotenv_values(
            args.env_file, interpolate=False
        )["DASHSCOPE_API_KEY"]
    pcm = fixture(args.wav, 20)
    rng = random.Random(173)
    cases = []
    for rep in range(4):
        modes = ["drain", "vad", "local"]
        rng.shuffle(modes)
        cases.extend((rep, mode) for mode in modes)
    if args.pilot:
        cases = [(0, "vad")]
    panel = Panel()
    try:
        frame(panel)
        async with client(4) as c:
            await asyncio.gather(*(ping(c) for _ in range(4)))
            for j, (rep, policy) in enumerate(cases):
                scope = smoke.ident()
                nonce = (1739000 if args.pilot else 1730000) + j
                try:
                    result = await run(c, panel, pcm, scope, rep, policy, nonce)
                    log("loop", rep=rep, policy=policy, nonce=nonce, **result)
                except Exception as exc:
                    log(
                        "failure",
                        rep=rep,
                        policy=policy,
                        nonce=nonce,
                        error=type(exc).__name__,
                    )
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wav", type=Path, required=True)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--pilot", action="store_true")
    smoke.session = smoke.ident()
    asyncio.run(main(parser.parse_args()))
