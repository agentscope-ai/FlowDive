"""Opt-in Responses API evaluation. Only an isolated synthetic player can receive clicks."""

import argparse
import base64
import json
import os
import secrets
import struct
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, sleep, time
from uuid import uuid4

from fastapi.testclient import TestClient
from flowdive import FlowDive
from flowdive.schema import configured_model
from PIL import Image, ImageDraw, ImageFont
from reme_app.services.http import HttpService

WIDTH, HEIGHT = 1000, 720
BUTTON = (410, 410, 590, 540)


def player(playing: bool) -> str:
    image = Image.new("RGB", (WIDTH, HEIGHT), "#eef2f9")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((170, 85, 830, 630), 35, fill="white")
    draw.rounded_rectangle(BUTTON, 30, fill="#1461bf")
    font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 40)
    draw.text((500, 170), "Music Player", "#1b2544", font=font, anchor="mm")
    draw.text(
        (500, 275),
        "Playing" if playing else "Paused",
        "#1b2544",
        font=font,
        anchor="mm",
    )
    draw.text(
        (500, 475), "Pause" if playing else "Play", "white", font=font, anchor="mm"
    )
    data = BytesIO()
    image.save(data, "JPEG")
    return base64.b64encode(data.getvalue()).decode()


def synthesize(directory: Path) -> bytes:
    path = directory / "command.wav"
    subprocess.run(
        [
            "/usr/bin/say",
            "-v",
            "Tingting",
            "-o",
            str(path),
            "--file-format=WAVE",
            "--data-format=LEI16@16000",
            "暂停音乐",
        ],
        check=True,
    )
    with wave.open(str(path)) as wav:
        assert (wav.getnchannels(), wav.getframerate(), wav.getsampwidth()) == (
            1,
            16000,
            2,
        )
        return wav.readframes(wav.getnframes()) + bytes(32_000)


def send_frame(ws, event, playing, **fields):
    frame = str(uuid4())
    ws.send_json(
        {
            **event,
            "type": "frame",
            "frame": frame,
            "width": WIDTH,
            "height": HEIGHT,
            "jpeg": player(playing),
            **fields,
        }
    )
    return frame


def recognize(ws, turn, pcm, playing):
    stream = uuid4()
    ws.send_json({"type": "listen", "stream": str(stream)})
    ready = ws.receive_json()
    assert ready.get("state") == "ready", ready
    start = perf_counter()

    def feed():
        for index in range(len(pcm) // 960):
            packet = struct.pack("!16sIQ", stream.bytes, index, int(time() * 1000))
            ws.send_bytes(packet + pcm[index * 960 : (index + 1) * 960])
            sleep(0.030)
        # Bound the test if no final was detected.
        ws.send_json({"type": "history"})

    previews = 0
    finals = []
    with ThreadPoolExecutor(max_workers=1) as pool:
        feeder = pool.submit(feed)
        while True:
            event = ws.receive_json()
            if event["type"] == "history":
                break
            if event["type"] == "capture":
                assert event["turn"] == turn
                send_frame(ws, event, playing)
                previews += 1
                continue
            assert event["type"] == "asr" and event["stream"] == str(stream), event
            if event["state"] == "started":
                ws.send_json({"type": "prefill", "turn": turn})
            elif event["state"] == "final":
                finals.append(event["text"])
                final_ms = round(1000 * (perf_counter() - start))
            else:
                assert event["state"] == "partial", event
        feeder.result()
    ws.send_json({"type": "mute", "stream": str(stream)})
    assert (
        previews == len(finals) == 1
        and "".join(c for c in finals[0] if c.isalpha()) == "暂停音乐"
    ), finals
    return finals[0], final_ms


def run(client, model: str, playing: bool, pcm: bytes | None, slow: bool = False) -> bool:
    turn = str(uuid4())
    expected = int(playing)
    clicks = reviews = frames = 0
    checking_reply = False
    first = None
    trace = []
    active = None
    state = "step_limit"
    with client.websocket_connect(
        "/api/session",
        headers={"Authorization": "Bearer " + os.environ["FLOWDIVE_TOKEN"]},
    ) as ws:
        assert ws.receive_json()["type"] == "ready"
        text, asr_ms = (
            recognize(ws, turn, pcm, playing) if pcm else ("暂停音乐。", None)
        )
        start = perf_counter()
        ws.send_json({"type": "start", "slow": slow, "text": text, "turn": turn, "model": model})
        for _ in range(32):
            event = ws.receive_json()
            assert event["turn"] == turn
            if event["type"] == "capture":
                # Reply review keeps the answer on screen until the confirmation frame.
                if checking_reply:
                    reviews += 1
                    checking_reply = False
                frames += 1
                active = send_frame(
                    ws, event, playing, **({"after_ms": 1200} if clicks else {})
                )
            elif event["type"] == "action":
                action = event["action"]
                trace.append(action["verb"])
                if (
                    action["verb"] != "click"
                    or event["frame"] != active
                    or clicks >= expected
                ):
                    state = "unexpected_action"
                    break
                x, y = action["x"], action["y"]
                if not (
                    BUTTON[0] <= x <= BUTTON[2]
                    and BUTTON[1] <= y <= BUTTON[3]
                    and action.get("button") == "left"
                ):
                    state = "miss"
                    break
                first = round(1000 * (perf_counter() - start))
                clicks += 1
                playing = False
                ws.send_json(
                    {
                        "type": "receipt",
                        "turn": turn,
                        "id": event["id"],
                        "outcome": "sent",
                        "text": "sent",
                    }
                )
            elif event["type"] == "status":
                if event["state"] == "thinking":
                    reviews += int(event["text"] == "正在核对")
                    continue
                if event["state"] == "say":
                    checking_reply = slow
                    trace.append(event["text"])
                    continue
                state = event["state"]
                if state == "error":
                    trace.append(event["text"])
                break
        ws.send_json({"type": "stop"})
    ok = state == "done" and not playing and expected == clicks and bool(reviews) == slow
    print(
        json.dumps(
            {
                "model": model,
                "expected": expected,
                "clicks": clicks,
                "frames": frames,
                "reviews": reviews,
                "state": state,
                "asr_ms": asr_ms,
                "trace": trace,
                "first_ms": first,
                "elapsed_ms": round(1000 * (perf_counter() - start)),
                "ok": ok,
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    return ok


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=configured_model())
    parser.add_argument("--slow", action="store_true", help="Enable extra foreground review")
    parser.add_argument(
        "--speech",
        action="store_true",
        help="Use synthesized speech and real local ASR",
    )
    args = parser.parse_args()
    if not os.getenv("FLOWDIVE_API_KEY"):
        parser.error("Set FLOWDIVE_API_KEY")
    os.environ["FLOWDIVE_LANGUAGE"] = "zh"
    os.environ["FLOWDIVE_TOKEN"] = secrets.token_hex()
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        pcm = None
        if args.speech:
            models_dir = (
                Path(os.getenv("FLOWDIVE_HOME") or "~/.flowdive").expanduser()
                / "models"
            )
            (root / "models").symlink_to(models_dir.resolve(), target_is_directory=True)
            pcm = synthesize(root)
        app = FlowDive(workspace={"root": str(root)})
        with TestClient(HttpService(app).api) as client:
            outcomes = [
                run(client, args.model, initial, pcm, args.slow)
                for initial in (True, False)
            ]
    if not all(outcomes):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
