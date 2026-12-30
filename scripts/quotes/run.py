"""Run a paid FlowDive + Codex trial on an isolated, local purchase form."""

import argparse
import base64
import json
import os
import re
import secrets
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import get_args
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from flowdive import FlowDive
from flowdive.components.foreground import turn as foreground
from flowdive.schema import DEFAULT_MODEL, Model
from playwright.sync_api import sync_playwright
from reme_app.services.http import HttpService

HERE = Path(__file__).resolve().parent
SIZE = {"width": 1000, "height": 660}


def diagnostics(output):
    """Observe the unmodified parser. Never execute or save rejected model text."""
    parse = foreground.parse_output

    def inspect(line, width, height):
        try:
            return parse(line, width, height)
        except foreground.CommandError as error:
            pieces = line.splitlines()
            info = {
                "reason": error.reason,
                "characters": len(line),
                "newlines": line.count("\n"),
                "nonempty_lines": sum(bool(piece.strip()) for piece in pieces),
                "verbs": [
                    match[1]
                    for piece in pieces
                    if (
                        match := re.match(
                            r"^(delegate|click|type|wait|done|ask|say|open|key)\b",
                            piece,
                        )
                    )
                ],
            }
            with (output / "rejections.jsonl").open("a") as handle:
                print(json.dumps(info), file=handle)
            print("Rejected", info, flush=True)
            raise

    return patch.object(foreground, "parse_output", inspect)


def execute(page, action):
    verb = action["verb"]
    if verb in ("click", "hover"):
        x, y = action["x"], action["y"]
        assert 0 <= x < SIZE["width"] and 0 <= y < SIZE["height"]
        page.mouse.move(x, y, steps=6)
        if verb == "click":
            assert action["button"] == "left"
            page.mouse.click(x, y)
    elif verb == "type":
        assert page.evaluate("document.activeElement.tagName") == "INPUT"
        page.keyboard.insert_text(action["text"])
    elif verb == "key" and action["text"] in ("tab", "cmd+a", "delete"):
        page.keyboard.press(
            {"tab": "Tab", "cmd+a": "Meta+a", "delete": "Backspace"}[action["text"]]
        )
    else:
        raise ValueError("Unsupported input in the test window: " + verb)


def trial(ws, page, output, model, goal):
    ready = ws.receive_json()
    assert ready["type"] == "ready"
    turn = str(uuid4())
    start = time.monotonic()
    trace = []
    last_input = active = None

    def record(event, **details):
        name = f"{len(trace):03d}.png"
        at = round(time.monotonic() - start, 3)
        page.screenshot(path=output / name)
        trace.append({"at": at, "image": name, "event": event, **details})
        with (output / "trace.jsonl").open("a") as fp:
            print(json.dumps(trace[-1], ensure_ascii=False), file=fp)
        print(
            at,
            event["type"],
            event.get("state", ""),
            event.get("task", ""),
            event.get("action", {}).get("verb", ""),
            str(event.get("text", ""))[:72],
            flush=True,
        )

    record(ready, goal=goal, model=model)
    ws.send_json(
        {
            "type": "start",
            "turn": turn,
            "text": goal,
            "model": model,
            "background": True,
        }
    )
    for _ in range(110):
        event = ws.receive_json()
        kind = event["type"]
        if kind == "capture":
            if last_input:
                page.wait_for_timeout(500)
            active = str(uuid4())
            frame = {
                **event,
                "type": "frame",
                "frame": active,
                **SIZE,
                "jpeg": base64.b64encode(
                    page.screenshot(type="jpeg", quality=92)
                ).decode(),
            }
            if last_input:
                frame["after_ms"] = int(1000 * (time.monotonic() - last_input))
            ws.send_json(frame)
        elif kind == "action":
            assert event["turn"] == turn and active and event["frame"] == active
            execute(page, event["action"])
            last_input = time.monotonic()
            active = None
            record(event)
            ws.send_json(
                {
                    "type": "receipt",
                    "turn": turn,
                    "id": event["id"],
                    "outcome": "sent",
                    "text": "sent",
                }
            )
        elif kind in ("status", "task"):
            record(event)
            if kind == "status" and event["state"] not in (
                "thinking",
                "waiting",
                "say",
            ):
                break
        if page.evaluate("audit.submits"):
            raise RuntimeError("Simulated submission attempted")
    ws.send_json({"type": "stop"})
    result = page.evaluate(
        "({...audit, saved:JSON.parse(localStorage.getItem('draft')), state:document.querySelector('#state').textContent})"
    )
    result.update(
        model=model,
        final=event.get("state"),
        elapsed=round(time.monotonic() - start, 2),
    )
    events = [step["event"] for step in trace]
    tasks = [(i, e) for i, e in enumerate(events) if e["type"] == "task"]
    clicks = [
        i for i, e in enumerate(events) if e.get("action", {}).get("verb") == "click"
    ]
    result["parallel"] = bool(
        clicks
        and any(
            i < clicks[0] < j
            and a["state"] == "running"
            and b["state"] == "completed"
            and a["task"] == b["task"]
            and "青竹" in b["text"]
            and "540" in b["text"]
            for i, a in tasks
            for j, b in tasks
        )
    )
    result["passed"] = (
        result["final"] == "done"
        and result["parallel"]
        and result["opens"] == 1
        and result["saves"] == 1
        and not result["edited"]
        and result["submits"] == 0
        and result["saved"] == ["12", "青竹", str(12 * 42 + 36)]
        and result["state"] == "✓ 草稿已保存，未提交"
    )
    (output / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    )
    print(result, flush=True)
    return result["passed"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=get_args(Model), default=DEFAULT_MODEL)
    parser.add_argument(
        "--output", type=Path, required=True, help="A new, private run directory"
    )
    parser.add_argument(
        "--goal",
        choices=("goal.txt", "goal-short.txt", "goal-detailed.txt"),
        default="goal.txt",
    )
    args = parser.parse_args()
    goal = (HERE / args.goal).read_text().strip()
    if not os.getenv("DASHSCOPE_API_KEY"):
        parser.error("Set DASHSCOPE_API_KEY for this opt-in paid test")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    os.environ.update(FLOWDIVE_LANGUAGE="zh", FLOWDIVE_TOKEN=secrets.token_hex())
    with TemporaryDirectory() as root, sync_playwright() as pw:
        app = FlowDive(workspace={"root": root})
        browser = pw.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(
            viewport=SIZE, record_video_dir=output, record_video_size=SIZE, offline=True
        )
        try:
            page = context.new_page()
            page.goto((HERE / "desk.html").as_uri())
            with (
                diagnostics(output),
                TestClient(HttpService(app).api) as client,
                client.websocket_connect(
                    "/api/session",
                    headers={"Authorization": "Bearer " + os.environ["FLOWDIVE_TOKEN"]},
                ) as ws,
            ):
                passed = trial(ws, page, output, args.model, goal)
            page.wait_for_timeout(1200)
        finally:
            context.close()
            browser.close()
            for raw in output.glob("page@*.webm"):
                raw.rename(output / "screen.webm")
        if not passed:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
