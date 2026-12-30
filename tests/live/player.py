"""Opt-in DashScope playback checks. Uses synthetic images, never the real desktop."""

import base64
import os
from functools import cache
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from flowdive import FlowDive
from PIL import Image, ImageDraw, ImageFont
from reme_app.services.http import HttpService

pytestmark = pytest.mark.skipif(
    not os.getenv("DASHSCOPE_API_KEY"), reason="Requires DashScope credentials"
)


@cache
def player(state):
    im = Image.new("RGB", (1280, 832), "#f3f5f6")
    d = ImageDraw.Draw(im)

    def txt(x, y, t, size=19, color="#22252a"):
        f = ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", size)
        d.text((x, y), t, font=f, fill=color)

    d.rectangle((0, 0, 1280, 32), "#d2d9dd")
    txt(31, 4, "QQ音乐      文件      编辑      播放      窗口      帮助", 15)
    d.rectangle((0, 34, 205, 720), "#e9edef")
    txt(32, 60, "QQ音乐", 24)
    for i, name in enumerate(["推荐", "音乐馆", "我喜欢", "最近播放", "我的歌单"]):
        txt(32, 145 + i * 48, name, 17)
    txt(250, 77, "播放列表", 28)
    txt(
        250,
        172,
        "歌曲                                             歌手                                                 时长",
        17,
    )
    for n, song in enumerate(["雨后", "午后时光", "晴空", "原野"]):
        txt(
            250,
            233 + n * 64,
            f"{n + 1:02d}    {song}",
            21,
            "#059c77" if not n else "#22252a",
        )
        txt(650, 233 + n * 64, "测试歌手", 20)
        txt(1090, 233 + n * 64, "03:25")
    d.rectangle((0, 720, 1280, 832), "white")
    txt(36, 744, "雨后", 20)
    txt(36, 778, "测试歌手", 15)
    d.rounded_rectangle((300, 790, 980, 795), radius=2, fill="#dbe1e4")
    d.rounded_rectangle((300, 790, 486, 795), radius=2, fill="#00bf86")
    d.ellipse((618, 732, 662, 776), "#00bf86")
    if state == "playing":
        for x in [632, 643]:
            d.rectangle((x, 745, x + 4, 762), "white")
    elif state == "paused":
        d.polygon([(634, 743), (634, 765), (651, 754)], fill="white")
    for x in [560, 720]:
        txt(x, 739, "◀" if x == 560 else "▶", 23)
    txt(1024, 751, "音量", 16)
    d.rounded_rectangle((1078, 762, 1228, 767), radius=2, fill="#ccd7db")
    d.rounded_rectangle((1078, 762, 1123, 767), radius=2, fill="#00bf86")
    d.ellipse((1116, 758, 1129, 771), "#00bf86")
    if state == "hidden":
        d.rectangle((0, 711, 1280, 832), "#f3f5f6")
    buf = BytesIO()
    im.save(buf, format="JPEG", quality=82)
    return base64.b64encode(buf.getvalue()).decode()


def check(ws, request, state, expected):
    turn = str(uuid4())
    ws.send_json({"type": "start", "slow": True, "turn": turn, "text": request})
    wants_click = expected in {"click", "delayed"}
    final_states = (
        {"ask", "done"} if state == "hidden" else {"done" if wants_click else expected}
    )
    clicks = frames = after = reviews = 0
    answered = False
    frame = None
    for _ in range(40):
        event = ws.receive_json()
        assert event["turn"] == turn
        if event["type"] == "capture":
            frame = str(uuid4())
            frames += 1
            if clicks:
                after += 1
                if after == (2 if expected == "delayed" else 1):
                    state = "paused" if state == "playing" else "playing"
            ws.send_json(
                {
                    **event,
                    "type": "frame",
                    "frame": frame,
                    "width": 1280,
                    "height": 832,
                    "after_ms": 180 + 540 * (after - 1) if after else None,
                    "jpeg": player(state),
                }
            )
        elif event["type"] == "action":
            action = event["action"]
            assert wants_click and clicks == 0, action
            assert event["frame"] == frame
            assert action["verb"] == "click" and action["button"] == "left", action
            assert (action["x"] - 640) ** 2 + (action["y"] - 754) ** 2 <= 22**2, action
            clicks += 1
            ws.send_json(
                {
                    "type": "receipt",
                    "turn": turn,
                    "id": event["id"],
                    "outcome": "sent",
                    "text": "已派发，请核对新画面",
                }
            )
        elif event["type"] == "status":
            if event["state"] == "thinking":
                reviews += event["text"] in ("正在核对", "Checking")
                continue
            if event["state"] == "say":
                reviews += 1
                assert state == "hidden" and not answered, event
                answered = True
                continue
            assert event["state"] in final_states, event
            assert clicks == int(wants_click)
            if event["state"] == "done":
                assert answered if state == "hidden" else reviews > 0
                assert (
                    after >= (2 if expected == "delayed" else 1)
                    if clicks
                    else frames >= 2
                )
            print(
                request,
                state,
                event["state"],
                "clicks",
                clicks,
                "frames",
                frames,
                "reviews",
                reviews,
                event["text"],
            )
            return
        else:
            assert event["type"] == "speech" and state == "hidden", event
    pytest.fail("No final response")


@pytest.mark.parametrize(
    "state,zh,en,expected,prior_hold",
    [
        ("playing", "暂停操作。", "Pause what you are doing.", "hold", False),
        ("playing", "暂停。", "Pause.", "click", False),
        ("playing", "暂停音乐。", "Pause the music.", "delayed", False),
        ("paused", "播放音乐。", "Play music.", "delayed", False),
        ("playing", "播放音乐。", "Play music.", "done", False),
        ("paused", "暂停音乐。", "Pause the music.", "done", False),
        ("hidden", "暂停音乐。", "Pause the music.", "ask", False),
        ("playing", "播放音乐。", "Play music.", "done", True),
        ("paused", "播放音乐。", "Play music.", "click", True),
        ("playing", "暂停音乐。", "Pause the music.", "click", True),
    ],
)
def test_playback(tmp_path, monkeypatch, state, zh, en, expected, prior_hold):
    token = str(uuid4())
    monkeypatch.setenv("FLOWDIVE_TOKEN", token)
    app = FlowDive(workspace={"root": str(tmp_path)})
    with (
        TestClient(HttpService(app).api) as client,
        client.websocket_connect(
            "/api/session", headers={"Authorization": f"Bearer {token}"}
        ) as ws,
    ):
        assert ws.receive_json()["type"] == "ready"
        chinese = app.loaded_component("foreground").language == "zh"
        if prior_hold:
            check(
                ws,
                "暂停操作。" if chinese else "Pause what you are doing.",
                state,
                "hold",
            )
        check(ws, zh if chinese else en, state, expected)
