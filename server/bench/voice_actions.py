"""Bench only. Synthetic speech, AppKit-owned pixels and offscreen controls."""

import argparse
import asyncio
import json
import os
from pathlib import Path
from time import perf_counter as clock

import httpx
import smoke
from bench.mac_panel import Panel, center
from bench.overlap import history, message, ms, payload, stream
from bench.voice_cases import plan
from bench.speech_probe import Voice, fixture, listen, tts


class Turn:
    def __init__(self, client, panel, mode, size, index, blue, gap, scenario, speak):
        self.client = client
        self.panel = panel
        panel.reset(blue)
        self.blue = blue
        self.mode = mode
        self.scope = smoke.ident()
        self.fid = smoke.ident()
        self.history = history(index, size)
        self.gap = gap
        self.scenario = scenario
        self.speak = speak
        self.voice = Voice()
        self.started = []
        self.stopped = []
        self.partial = 0
        self.image = None
        self.registered = self.warmed = None
        self.rows = []
        self.replies = 0
        self.index = index
        self.size = size

    def capture(self):
        self.ticket = self.panel.ticket()
        self.image = self.panel.frame()
        self.captured = clock()
        b = center(self.image, self.blue)
        g = center(self.image, 1 - self.blue)
        selected = self.panel.target.selected
        blue_ok = max(b) < 40 if selected == self.blue else b[2] > b[1]
        green_ok = max(g) < 40 if selected == 1 - self.blue else g[1] > g[2]
        if not (blue_ok and green_ok):
            raise ValueError("Offscreen target colors not present")

    async def prefill(self):
        self.capture()
        meta = dict(model=smoke.MODEL, frame_id=self.fid, prefill=self.mode)
        if self.mode == "image_end":
            meta.update(messages=self.history, reasoning_effort="none")
        parts = {
            "meta": (None, json.dumps(meta, ensure_ascii=False), "application/json"),
            "frame": ("panel.jpg", self.image, "image/jpeg"),
        }
        async for item in stream(
            self.client, "/observe", self.scope, smoke.ident(), files=parts
        ):
            if item is None:
                if self.warmed is None or self.registered is None:
                    raise RuntimeError("Missing observation event")
                return
            if item["event"] == "frame_registered":
                self.registered = clock()
            if item["event"] == "completed":
                self.warmed = clock()
        raise RuntimeError("Failed observation")

    def event(self, kind, text):
        at = clock()
        if kind == "start":
            self.started.append(at)
            if len(self.started) == 1 and self.mode != "direct":
                self.group.create_task(self.prefill())
        elif kind == "stop":
            self.stopped.append(at)
        elif kind == "partial":
            self.partial += 1
        elif kind == "final":
            self.replies += 1
            self.group.create_task(self.decide(text, at, self.replies))

    async def decide(self, text, at, number):
        last_blue, last_green = text.rfind("蓝"), text.rfind("绿")
        if max(last_blue, last_green) < 0:
            raise ValueError("Unknown ASR target")
        is_blue = last_blue > last_green
        # The local gate uses the turn number, never the expected or recognized color.
        segment = number
        if len(self.voice.ends) < segment or not self.started:
            raise ValueError("Cannot align synthetic speech to local onset")
        start = self.voice.starts[segment - 1]
        end = self.voice.ends[segment - 1]
        onset = self.started[segment - 1] if len(self.started) >= segment else None
        row = dict(
            index=self.index,
            size=self.size,
            mode=self.mode,
            gap=self.gap,
            scenario=self.scenario,
            blue_side=self.blue,
            number=number,
            segment=segment,
            color="blue" if is_blue else "green",
            vad_ms=ms(onset, start),
            final_ms=ms(at, end),
            partials=self.partial,
            local_new_at_final=int(len(self.voice.starts) > segment),
            cloud_new_at_final=int(len(self.started) > segment),
            requested_tts=int(self.speak),
        )
        # Only this reversible fixture permits a new action after a confirmed click.
        if (
            self.scenario == "refresh"
            and number > 1
            and any(prior["result"] == "confirmed" for prior in self.rows)
        ):
            self.registered = self.warmed = None
            self.fid = smoke.ident()
            self.image = None
        if self.image is None:
            self.capture()
        row.update(capture_ms=ms(self.captured, end), warm_ms=ms(self.warmed, end))
        ticket = self.ticket
        user = message(self.fid, None if self.registered else self.image)
        user["content"][1]["text"] = (
            "用户说："
            + text
            + "。以最后一次要求为准。只输出一行 click:X,Y，X 和 Y 只能由数字组成。使用半角标点，不加空格、括号或其他文字。"
        )
        body = payload(self.history + [user])
        first = stop = done = usage = None
        answer = ""
        async for item in stream(
            self.client, "/v1/chat/completions", self.scope, smoke.ident(), json=body
        ):
            if item is None:
                done = clock()
                continue
            usage = item.get("usage") or usage
            for option in item.get("choices", []):
                answer += option["delta"].get("content") or ""
                if first is None and answer:
                    first = clock()
                stop = option.get("finish_reason") or stop
        if done is None or not usage:
            raise ValueError("No command completion")
        if self.scenario == "changed":
            self.panel.reset(1 - self.blue)
        row.update(
            first_ms=ms(first, end),
            done_ms=ms(done, end),
            model_ms=ms(done, at),
            tokens=usage["prompt_tokens"],
            cached=usage["prompt_tokens_details"]["cached_tokens"],
            local_new_at_check=int(len(self.voice.starts) > segment),
            cloud_new_at_check=int(len(self.started) > segment),
        )
        if (
            len(self.voice.starts) > segment
            or len(self.started) > segment
            or number != self.replies
        ):
            status = "superseded"
        else:
            status = self.panel.fire(answer, stop, ticket)
        row.update(
            receipt_ms=None,
            frame_ms=None,
            duplicate=None,
            tts_ms=None,
            audio_ms=None,
            packets=0,
        )
        if status == "sent":
            received = self.panel.target.received
            actual = self.panel.target.selected
            expected = self.blue if is_blue else 1 - self.blue
            row["duplicate"] = self.panel.fire(answer, stop, ticket)
            after = self.panel.frame()
            marked = max(center(after, expected)) < 40
            confirmed = clock()
            row.update(receipt_ms=ms(received, end), frame_ms=ms(confirmed, end))
            status = "confirmed" if actual == expected and marked else "wrong"
            if status == "confirmed" and self.speak:

                def accept(n):
                    if len(self.voice.starts) > segment or len(self.started) > segment:
                        return False
                    if row["tts_ms"] is None:
                        row.update(
                            tts_ms=ms(clock(), confirmed), audio_ms=ms(clock(), end)
                        )
                    row["packets"] += 1
                    return True

                await tts(is_blue, accept)
        row["result"] = status
        self.rows.append(row)

    async def run(self, path):
        try:
            async with asyncio.TaskGroup() as self.group:
                await listen(fixture(path, self.gap), self.voice, self.event)
            if not self.rows:
                raise ValueError("No ASR final")
            for row in sorted(self.rows, key=lambda r: r["number"]):
                row["finals"] = self.replies
                row["second_local_ms"] = (
                    ms(self.voice.starts[1], self.voice.ends[0])
                    if len(self.voice.starts) > 1
                    else None
                )
                row["second_cloud_ms"] = (
                    ms(self.started[1], self.voice.ends[0])
                    if len(self.started) > 1
                    else None
                )
                print(json.dumps(row), flush=True)
        finally:
            resp = await self.client.delete(
                "/scopes/" + self.scope,
                headers=smoke.headers(self.scope, smoke.ident()),
            )
            resp.raise_for_status()


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", type=Path)
    variant = parser.add_mutually_exclusive_group()
    variant.add_argument("--pilot", action="store_true")
    variant.add_argument("--refresh", action="store_true")
    parser.add_argument("--start-at", type=int, default=0)
    args = parser.parse_args()
    smoke.session = smoke.ident()
    panel = Panel()
    try:
        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:" + os.environ["PORT"],
            headers={"Authorization": "Bearer " + os.environ["VLLM_API_KEY"]},
            trust_env=False,
            timeout=40,
        ) as client:
            (await client.get("/health")).raise_for_status()
            offset, cases = plan(args.refresh, args.pilot)
            for i, (mode, size, blue, gap, scenario, speak) in enumerate(cases):
                if i < args.start_at:
                    continue
                index = offset + i
                await Turn(
                    client, panel, mode, size, index, blue, gap, scenario, speak
                ).run(args.wav)
    finally:
        panel.close()


if __name__ == "__main__":
    asyncio.run(main())
