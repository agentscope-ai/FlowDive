"""Drive the same authenticated WebSocket as Swift using synthetic desktop events."""

import asyncio
import base64
import json
from io import BytesIO
from pathlib import Path
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from reme_app.services.http import HttpService
from starlette.websockets import WebSocketDisconnect

from flowdive import FlowDive
from flowdive.components.foreground import desktop, turn
from flowdive.components.foreground.prefill import fast_context
from flowdive.components.session import Journal
from flowdive.diagnostics import Diagnostics

COMPLETE = '{"verdict":"complete","evidence":"verified","next_action_plan":""}'
HEADERS = {"Authorization": "Bearer local-test"}


def frame(capture, color="blue"):
    buffer = BytesIO()
    Image.new("RGB", (128, 96), color).save(buffer, "JPEG")
    return {
        **capture,
        "type": "frame",
        "frame": str(uuid4()),
        "width": 128,
        "height": 96,
        "jpeg": base64.b64encode(buffer.getvalue()).decode(),
    }


@pytest.fixture
def service(monkeypatch, tmp_path):
    monkeypatch.setenv("FLOWDIVE_TOKEN", "local-test")
    monkeypatch.setenv("FLOWDIVE_LANGUAGE", "zh")
    monkeypatch.delenv("FLOWDIVE_API_KEY", raising=False)
    monkeypatch.delenv("FLOWDIVE_MODEL", raising=False)
    app = FlowDive(workspace={"root": str(tmp_path)})
    with TestClient(HttpService(app).api) as client:
        yield app, client


def connect(service):
    return service[1].websocket_connect("/api/session", headers=HEADERS)


def command_queue(service, *commands, tokens=123):
    model = service[0].loaded_component("inference")
    history = []
    replies = iter(commands)

    async def generate(model, messages, *, review=False, on_delta=None):
        if review:
            return COMPLETE, 40
        history.append(messages)
        return next(replies), tokens

    model.generate = generate
    return history


def next_event(ws, kind):
    while True:
        event = ws.receive_json()
        if event["type"] == kind:
            return event
        if event["type"] == "status":
            assert event["state"] in {"thinking", "waiting"}, event


def start(ws, turn="t1", text="输入测试文字", background=False, **options):
    # These scenarios exercise the optional review path, including its final screen check.
    ws.send_json(
        {"type": "start", "turn": turn, "text": text, "background": background, "slow": True, **options}
    )
    capture = next_event(ws, "capture")
    assert capture["turn"] == turn
    ws.send_json(frame(capture))


def finish(ws, color="blue", cursor=None):
    ws.send_json({**frame(next_event(ws, "capture"), color), "cursor": cursor})
    event = next_event(ws, "status")
    assert event["state"] == "done", event


def receipt(action, outcome="sent", text="sent"):
    return {"type": "receipt", "turn": action["turn"], "id": action["id"], "outcome": outcome, "text": text}


def test_auth_exclusivity_and_recovery(service, tmp_path):
    _app, client = service
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/api/session"):
        pytest.fail("Accepted missing token")
    history = command_queue(service, 'type:"FlowDive"', "done")
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        with pytest.raises(WebSocketDisconnect), connect(service):
            pytest.fail("Accepted two desktop owners")
        start(ws)
        action = next_event(ws, "action")
        assert action["action"] == {"verb": "type", "text": "FlowDive"}
        ws.send_json({**receipt(action), "id": str(uuid4())})
        ws.send_json(receipt(action))
        ws.send_json(receipt(action))
        ws.send_json(frame(next_event(ws, "capture"), "green"))
        finish(ws, "green")
        ws.send_json({"type": "history"})
        assert next_event(ws, "history")["sessions"][0]["session"] == sid
    assert len(history) == 2
    assert history[1][: len(history[0])] == history[0]
    with connect(service) as ws:
        assert ws.receive_json()["session"] != sid
        ws.send_json({"type": "open", "session": sid})
        assert next_event(ws, "ready")["session"] == sid
    restored = Journal(tmp_path / "sessions" / sid)
    assert restored.pending is None
    assert [e.kind for e in restored.events].count("receipt") == 1


def test_barge_in_drops_late_even_if_transport_ignores_cancel(service):
    model = service[0].loaded_component("inference")
    started = Event()
    cancelled = Event()

    async def generate(model, messages, *, review=False, on_delta=None):
        if review:
            return COMPLETE, 40
        if not started.is_set():
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.set()
                return "click:10,10", 20
        return "hold", 88

    model.generate = generate
    with connect(service) as ws:
        ws.receive_json()
        start(ws)
        assert started.wait(3)
        start(ws, "t2", "暂停操作")
        assert cancelled.wait(3)
        assert ws.receive_json() == {
            "type": "status",
            "turn": "t2",
            "state": "hold",
            "text": "已暂停助手操作",
        }


@pytest.fixture
def prepared(monkeypatch):
    ready = Event()
    finished = desktop.Preparation._finished

    def recorded(self, task):
        finished(self, task)
        if self.latest:
            ready.set()

    monkeypatch.setattr(desktop.Preparation, "_finished", recorded)
    return ready


def test_preview_never_persists_or_dispatches(service, tmp_path, prepared):
    history = command_queue(service, "click:7,21")
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        ws.send_json({"type": "prefill", "turn": "t"})
        ws.send_json(frame(next_event(ws, "capture")))
        assert prepared.wait(3)
        ws.send_json({"type": "revoke"})
        ws.send_json({"type": "history"})
        assert ws.receive_json() == {"type": "history", "sessions": []}
    assert not history
    assert not (tmp_path / "sessions" / sid).exists()


def test_default_fast_preserves_delegate_across_turns_and_uses_result_once(service):
    calls = scripted_roles(
        service, ["delegate:网页", "open:PowerPoint", "done", "wait:D1", "open:/tmp/site.html", "done"], []
    )
    release = Event()

    async def run(session, task, hint, directory, **kwargs):
        assert kwargs["model"] == "deepseek-v4.1-flash-1214"
        assert await asyncio.to_thread(release.wait, 5)
        return "/tmp/site.html"

    service[0].loaded_component("background").run = run
    with connect(service) as ws:
        ws.receive_json()

        def submit(turn, text):
            ws.send_json({"type": "start", "turn": turn, "text": text, "background": True})
            capture = next_event(ws, "capture")
            assert capture["turn"] == turn
            ws.send_json(frame(capture))

        submit("web", "让后台做网页")
        assert next_event(ws, "task")["state"] == "running"
        next_event(ws, "capture")
        submit("slides", "我们先来做个 PPT")
        action = next_event(ws, "action")
        assert action["action"]["text"] == "PowerPoint"
        ws.send_json(receipt(action))
        ws.send_json(frame(next_event(ws, "capture"), "green"))
        assert terminal(ws)["state"] == "done"
        submit("open", "等后台做好了帮我打开那个网页")
        assert next_event(ws, "status")["state"] == "waiting"
        release.set()
        assert next_event(ws, "task")["state"] == "completed"
        ws.send_json(frame(next_event(ws, "capture"), "red"))
        result = next_event(ws, "action")
        assert result["action"]["text"] == "/tmp/site.html"
        ws.send_json(receipt(result))
        ws.send_json(frame(next_event(ws, "capture")))
        assert terminal(ws)["state"] == "done"
    assert len(calls) == 6 and not any(slow for slow, _ in calls)
    assert json.dumps(calls[4][1]).count("/tmp/site.html") == 1


@pytest.mark.parametrize("stop", [False, True])
def test_idle_delivery_needs_a_fresh_mac_turn_and_never_replays(service, stop):
    history = command_queue(service, "delegate:网页", "done", "done", "done")
    release = Event()

    async def run(*args, **kwargs):
        assert await asyncio.to_thread(release.wait, 5)
        return "/tmp/site.html"

    service[0].loaded_component("background").run = run
    with connect(service) as ws:
        ws.receive_json()
        start(ws, text="做好后打开网页", background=True, slow=False)
        assert next_event(ws, "task")["state"] == "running"
        ws.send_json(frame(next_event(ws, "capture")))
        assert terminal(ws)["state"] == "done"
        if stop:
            ws.send_json({"type": "stop"})
        release.set()
        assert next_event(ws, "task")["state"] == "completed"
        ws.send_json({"type": "resume", "task": "D1", "turn": "wake"})
        if not stop:
            capture = next_event(ws, "capture")
            assert capture["turn"] == "wake"
            ws.send_json(frame(capture, "green"))
            assert terminal(ws)["state"] == "done"
            context = json.dumps(history[-1], ensure_ascii=False)
            assert context.count("/tmp/site.html") == context.count("做好后打开网页") == 1
            assert "D1 已交付" in context and "[observation]" in context
            ws.send_json({"type": "resume", "task": "D1", "turn": "duplicate"})
        start(ws, turn="next", slow=False)
        assert terminal(ws)["state"] == "done"
    assert len(history) == (3 if stop else 4)


@pytest.mark.parametrize("last_action", ["done", "show:42,23"])
def test_delivery_during_final_inference_is_offered_with_done(service, last_action):
    release, deciding, finish_turn = Event(), Event(), Event()
    calls = []

    async def run(*args, **kwargs):
        assert await asyncio.to_thread(release.wait, 5)
        return "Guide ready"

    async def generate(model, messages, **kwargs):
        calls.append(messages)
        if len(calls) == 1:
            return "delegate:网页", 20
        if len(calls) == 2:
            deciding.set()
            assert await asyncio.to_thread(finish_turn.wait, 5)
            return last_action, 20
        return "done", 20

    service[0].loaded_component("background").run = run
    service[0].loaded_component("inference").generate = generate
    with connect(service) as ws:
        ws.receive_json()
        start(ws, background=True, slow=False)
        assert next_event(ws, "task")["state"] == "running"
        ws.send_json(frame(next_event(ws, "capture")))
        assert deciding.wait(5)
        release.set()
        assert next_event(ws, "task")["state"] == "completed"
        finish_turn.set()
        if last_action.startswith("show:"):
            ws.send_json(receipt(next_event(ws, "action")))
        status = terminal(ws)
        assert status["text"] == ("已完成" if last_action == "done" else "已标注")
        assert status["state"] == "done" and status["task"] == "D1"
        ws.send_json({"type": "resume", "task": "D1", "turn": "wake"})
        capture = next_event(ws, "capture")
        assert capture["turn"] == "wake"
        ws.send_json(frame(capture))
        assert "task" not in terminal(ws)
    assert "Guide ready" not in str(calls[1])
    assert str(calls[2]).count("Guide ready") == 1


def test_fast_answer_ends_turn_without_review_or_extra_capture(service):
    calls = scripted_roles(service, ["say:你好。"], [])
    with connect(service) as ws:
        ws.receive_json()
        start(ws, slow=False)
        assert ws.receive_json()["type"] == "reply"
        assert ws.receive_json()["state"] == "say"
        assert ws.receive_json()["state"] == "done"
    assert [slow for slow, _ in calls] == [False]


@pytest.mark.parametrize(("reason", "count"), [("unknown", 1), ("cycle", 2), ("limit", 1)])
def test_fast_stops_without_review_when_unsafe_or_at_limit(service, monkeypatch, reason, count):
    if reason == "limit":
        desk = service[0].loaded_component("foreground")
        monkeypatch.setattr(desk, "settings", desk.settings.model_copy(update={"max_steps": 1}))
    calls = scripted_roles(service, ["click:9,10"] * count, [])
    with connect(service) as ws:
        ws.receive_json()
        start(ws, slow=False)
        for index in range(count):
            action = next_event(ws, "action")
            ws.send_json(receipt(action, "unknown" if reason == "unknown" else "sent"))
            if index + 1 < count:
                ws.send_json(frame(next_event(ws, "capture")))
        assert terminal(ws)["state"] == "hold"
    assert len(calls) == count and not any(slow for slow, _ in calls)


def test_delegate_wait_receives_exactly_one_result(service):
    history = command_queue(service, "delegate:对比报价", "wait:D1", "done")
    worker = service[0].loaded_component("background")

    async def run(session, task, hint, directory, **kwargs):
        assert kwargs["model"] == "qwen3.8-max"
        assert hint == "对比报价"
        assert "输入测试文字" in (directory / "history.md").read_text()
        assert len(list((directory / "materials").iterdir())) == 1
        return "最低报价 1234"

    worker.run = run
    with connect(service) as ws:
        ws.receive_json()
        start(ws, background=True, model="qwen3.8-max")
        assert next_event(ws, "task")["task"] == "D1"
        for _ in range(2):
            ws.send_json(frame(next_event(ws, "capture")))
        finish(ws)
    assert json.dumps(history[-1], ensure_ascii=False).count("最低报价 1234") == 1


def test_unapproved_worker_and_invalid_command_stop(service):
    command_queue(service, "delegate:分析", "click:1,2\nclick:2,3")
    with connect(service) as ws:
        ws.receive_json()
        start(ws)
        assert ws.receive_json()["state"] == "hold"
        start(ws, "t2")
        assert ws.receive_json()["state"] == "error"


def test_history_exports_only_committed_prefix_and_survives_partial_tail(tmp_path):
    journal = Journal(tmp_path)
    journal.append("user", "a")
    journal.append("assistant", "done")
    journal.append("user", "b")
    journal.append("summary", "summary a", through=2)
    journal.append("user", "c")
    journal.append("summary", "summary ab", through=3)
    with journal.log.open("ab") as stream:
        stream.write(b'{"seq":7')
    restored = Journal(tmp_path)
    assert [e.text for e in restored.visible()] == ["summary ab", "c"]
    restored.append("assistant", "done")
    assert len(Journal(tmp_path).events) == 7


def test_cross_language_fixture():
    data = Path(__file__).parents[2] / "tests/fixtures/desktop.jsonl"
    events = [json.loads(line) for line in data.read_text().splitlines()]
    from flowdive.schema import Action

    assert Action.model_validate(events[2]["action"]).verb == "click"


def test_preview_reuses_bytes_but_action_names_fresh_native_frame(service, prepared):
    history = command_queue(service, "click:10,20")
    with connect(service) as ws:
        ws.receive_json()
        ws.send_json({"type": "prefill", "turn": "t1"})
        preview = frame(next_event(ws, "capture"))
        ws.send_json({**preview, "cursor": {"x": 4, "y": 5}})
        assert prepared.wait(3)
        ws.send_json({"type": "start", "turn": "t1", "text": "点击"})
        fresh = frame(next_event(ws, "capture"))
        ws.send_json({**fresh, "cursor": {"x": 6, "y": 7}})
        assert next_event(ws, "action")["frame"] == fresh["frame"]
        assert history[0][1]["content"][0]["image_url"].endswith(preview["jpeg"])
        assert history[0][-1]["content"].splitlines()[0].endswith(" · cursor 6,7")
        assert "open:目标应用名" in history[0][-1]["content"]


def test_preview_keeps_prior_dialogue_but_only_sends_the_new_turn_image(service, prepared, tmp_path):
    history = command_queue(service, "done", "hold")
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        start(ws, text="上一轮")
        finish(ws)
        ws.send_json({"type": "prefill", "turn": "next"})
        ws.send_json(frame(next_event(ws, "capture"), "green"))
        assert prepared.wait(3)
        start(ws, "next", "继续")
        assert terminal(ws)["state"] == "hold"

    messages = [m["content"] for m in history[-1][1:]]
    assert "[user] 上一轮" in messages and "[user] 继续" in messages
    assert sum(isinstance(content, list) for content in messages) == 1
    assert sum(str(content).startswith("[screen]") for content in messages) == 1
    journal = Journal(tmp_path / "sessions" / sid)
    assert journal.events[0].screen
    assert (journal.images / f"{journal.events[0].image}.jpg").is_file()


def test_revoke_excludes_old_images_from_renewed_sharing(service):
    history = command_queue(service, "done", "done")
    with connect(service) as ws:
        ws.receive_json()
        start(ws)
        finish(ws)
        ws.send_json({"type": "revoke"})
        start(ws, "t2")
        finish(ws)
    assert sum(isinstance(m["content"], list) for m in history[1]) == 1
    assert history[1][1]["content"].startswith("[user]")


def test_missing_receipt_survives_restart_without_blocking_word(service, tmp_path):
    command_queue(service, "click:5,10", "open:Microsoft Word", "done")
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        start(ws)
        click = next_event(ws, "action")
        assert "confirm" not in click
    with connect(service) as ws:
        ws.receive_json()
        ws.send_json({"type": "open", "session": sid})
        assert "结果未知" in next_event(ws, "ready")["text"]
        ws.send_json({"type": "history"})
        assert ws.receive_json()["type"] == "history"
        start(ws, "t2", "打开 Word")
        word = ws.receive_json()
        assert word["action"] == {"verb": "open", "text": "Microsoft Word"}
        assert "confirm" not in word
        ws.send_json(receipt(word))
        ws.send_json(frame(next_event(ws, "capture"), "green"))
        finish(ws, "green")
    restored = Journal(tmp_path / "sessions" / sid)
    assert str(restored.pending.action) == click["id"]
    assert [e.text for e in restored.events if e.kind == "dispatched"] == [
        "click:5,10",
        "open:Microsoft Word",
    ]


def test_repeated_write_on_unchanged_screen_gets_a_new_action_id(service):
    command_queue(service, 'type:"hello"', 'type:"hello"\n')
    with connect(service) as ws:
        ws.receive_json()
        start(ws)
        action = next_event(ws, "action")
        ws.send_json(receipt(action))
        ws.send_json(frame(next_event(ws, "capture")))
        repeated = next_event(ws, "action")
        assert repeated["action"] == action["action"]
        assert repeated["id"] != action["id"] and repeated["frame"] != action["frame"]
        assert "confirm" not in repeated


def test_late_receipt_settles_only_its_action_and_not_run_stops_current_turn(service, tmp_path):
    command_queue(service, "click:5,10", "key:return")
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        start(ws)
        old = next_event(ws, "action")
        ws.send_json({"type": "stop"})
        start(ws, "next", "按回车")
        current = next_event(ws, "action")
        assert "confirm" not in current
        ws.send_json({**receipt(current), "turn": old["turn"]})
        ws.send_json(receipt(old))
        ws.send_json(receipt(old))
        ws.send_json({"type": "history"})
        assert ws.receive_json()["type"] == "history"
        ws.send_json(receipt(current, "not_run", "焦点已改变"))
        result = ws.receive_json()
        assert result["turn"] == "next" and result["state"] == "hold"
    journal = Journal(tmp_path / "sessions" / sid)
    assert journal.pending is None
    assert [str(e.action) for e in journal.events if e.kind == "receipt"] == [old["id"], current["id"]]


@pytest.mark.parametrize(
    ("reason", "detail", "choice"),
    [
        ("app_not_found", "No match", "key:cmd+space"),
        ("app_ambiguous", "Editor One, Editor Two", "ask:要打开哪个编辑器？"),
    ],
)
def test_app_lookup_returns_receipt_and_fresh_screen_to_model(service, tmp_path, reason, detail, choice):
    history = command_queue(service, "open:Editor", choice)
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        start(ws, text="打开编辑器")
        action = next_event(ws, "action")
        ws.send_json({**receipt(action, "not_run", detail), "reason": reason})
        fresh = frame(next_event(ws, "capture"), "green")
        ws.send_json(fresh)
        if choice.startswith("key:"):
            follow_up = next_event(ws, "action")
            assert follow_up["frame"] == fresh["frame"] != action["frame"]
            assert follow_up["action"] == {"verb": "key", "text": "cmd+space"}
            ws.send_json(receipt(follow_up, "not_run", "焦点已改变"))
            assert ws.receive_json()["state"] == "hold"
        else:
            assert ws.receive_json()["state"] == "ask"

    assert len(history) == 2
    assert history[1][-3]["content"] == f"[receipt] not_run: {reason}: {detail} · #{action['id'][:8]}"
    assert history[1][-2]["content"][0]["image_url"].endswith(fresh["jpeg"])
    assert history[1][-1]["content"].startswith("[observation]")
    restored = Journal(tmp_path / "sessions" / sid)
    assert next(e for e in restored.events if e.kind == "receipt").reason == reason


@pytest.mark.parametrize(
    "metadata",
    [
        {"app": "Editor"},
        {"cursor": {"x": 128, "y": 0}},
        {"cursor": {"x": 0, "y": 96}},
        {"cursor": {"x": -1, "y": 0}},
        {"cursor": {"x": 0, "y": -1}},
        {"cursor": {"x": 1}},
        {"cursor": {"x": 1.5, "y": 1}},
        {"cursor": {"x": "1", "y": 1}},
        {"cursor": {"x": True, "y": 1}},
        {"cursor": {"x": 1, "y": 1, "display": 2}},
    ],
)
def test_frame_rejects_invalid_metadata(service, metadata):
    history = command_queue(service, "done")
    with connect(service) as ws:
        ws.receive_json()
        ws.send_json({"type": "start", "turn": "t1", "text": "观察屏幕"})
        capture = next_event(ws, "capture")
        ws.send_json({**frame(capture), **metadata})
        with pytest.raises(WebSocketDisconnect) as stopped:
            ws.receive_json()
        assert stopped.value.code == 1008
    assert not history


def test_cursor_follows_each_frame_without_changing_the_user_request(service):
    history = command_queue(service, "click:42,61", "wait", "done")
    with connect(service) as ws:
        ws.receive_json()
        ws.send_json({"type": "start", "turn": "t1", "text": "暂停音乐", "slow": True})
        ws.send_json({**frame(next_event(ws, "capture")), "cursor": {"x": 0, "y": 0}})
        ws.send_json(receipt(next_event(ws, "action")))
        fresh = frame(next_event(ws, "capture"))
        ws.send_json({**fresh, "after_ms": 180, "cursor": {"x": 127, "y": 95}})
        ws.send_json({**frame(next_event(ws, "capture")), "after_ms": 720})
        finish(ws)
    assert history[0][-2]["content"] == "[user] 暂停音乐"
    assert [step[-1]["content"].splitlines()[0] for step in history] == [
        "[screen] 128×96 · 新请求，尚未操作 · cursor 0,0",
        "[observation] 128×96 · 180 ms after input · cursor 127,95",
        "[observation] 128×96 · 720 ms after input",
    ]


def test_spotlight_stays_hidden_on_shared_display(service):
    history = command_queue(service, "key:cmd+space", "wait", "wait", "say:共享屏幕上看不到聚焦搜索框。")
    with connect(service) as ws:
        ws.receive_json()
        start(ws, text="用聚焦搜索打开计算器")
        shortcut = next_event(ws, "action")
        assert shortcut["action"] == {"verb": "key", "text": "cmd+space"}
        ws.send_json(receipt(shortcut))
        for elapsed in (180, 720, 1260):
            fresh = frame(next_event(ws, "capture"))
            ws.send_json({**fresh, "after_ms": elapsed})
        assert ws.receive_json()["state"] == "say"
        finish(ws)
    assert history[0][-1]["content"].splitlines()[0] == "[screen] 128×96 · 新请求，尚未操作"
    assert [step[-1]["content"] for step in history[1:]] == [
        f"[observation] 128×96 · {ms} ms after input" for ms in (180, 720, 1260)
    ]
    assert sum(str(m["content"]).startswith("[dispatched]") for m in history[-1]) == 1


def test_model_drives_spotlight_one_fresh_frame_at_a_time(service):
    commands = ["open:Editor", "key:cmd+space", "wait", 'type:"Editor"', "click:60,20", "done"]
    history = command_queue(service, *commands)
    with connect(service) as ws:
        ws.receive_json()
        start(ws, text="打开编辑器")
        lookup = next_event(ws, "action")
        ws.send_json({**receipt(lookup, "not_run", "No match"), "reason": "app_not_found"})
        for color, expected in [
            ("green", {"verb": "key", "text": "cmd+space"}),
            ("gray", None),
            ("yellow", {"verb": "type", "text": "Editor"}),
            ("purple", {"verb": "click", "x": 60, "y": 20, "button": "left"}),
        ]:
            fresh = frame(next_event(ws, "capture"), color)
            ws.send_json(fresh)
            if expected:
                action = next_event(ws, "action")
                assert action["frame"] == fresh["frame"]
                assert action["action"] == expected
                ws.send_json(receipt(action))
        ws.send_json(frame(next_event(ws, "capture"), "white"))
        finish(ws, "white")
    assert len(history) == len(commands)
    assert len({step[-2]["content"][0]["image_url"] for step in history[1:]}) == len(commands) - 1


@pytest.mark.parametrize(
    ("command", "reason"),
    [
        ("open:Editor", None),
        ("click:10,10", "app_not_found"),
        ("open:Editor", "target_changed"),
        ("key:cmd+s", "target_changed"),
        ("open:~/Editor.app", "app_not_found"),
        ("open:https://example.org", "app_ambiguous"),
    ],
)
def test_unrelated_failure_reason_cannot_resume_input(service, command, reason):
    history = command_queue(service, command)
    with connect(service) as ws:
        ws.receive_json()
        start(ws)
        action = next_event(ws, "action")
        event = receipt(action, "not_run", "未找到指定应用")
        if reason:
            event["reason"] = reason
        ws.send_json(event)
        result = ws.receive_json()
        assert result["state"] == "hold" and result["text"] == event["text"]
    assert len(history) == 1


def test_changed_target_reobserves_once_without_replaying_old_coordinates(service):
    history = command_queue(service, "scroll:10,20,down", "click:45,50")
    with connect(service) as ws:
        ws.receive_json()
        start(ws)
        first = next_event(ws, "action")
        ws.send_json({**receipt(first, "not_run"), "reason": "target_changed"})
        fresh = frame(next_event(ws, "capture"), "green")
        ws.send_json(fresh)
        second = next_event(ws, "action")
        assert second["frame"] == fresh["frame"] != first["frame"]
        assert second["action"]["verb"] == "click" and second["action"]["x"] == 45
        ws.send_json({**receipt(second, "not_run"), "reason": "target_changed"})
        assert ws.receive_json()["state"] == "hold"
    assert len(history) == 2
    assert "target_changed" in history[1][-3]["content"]


def test_unknown_receipt_gets_a_new_observation_without_replaying_input(service):
    history = []

    async def generate(model, messages, *, review=False, on_delta=None):
        history.append(messages)
        return (COMPLETE if review else "click:5,10"), 45

    service[0].loaded_component("inference").generate = generate
    with connect(service) as ws:
        ws.receive_json()
        start(ws)
        action = next_event(ws, "action")
        ws.send_json(receipt(action, "unknown", "输入被中断"))
        assert ws.receive_json()["state"] == "thinking"
        capture = ws.receive_json()
        assert capture["type"] == "capture"
        ws.send_json(frame(capture, "green"))
        finish(ws, "green")
    assert len(history) == 2
    assert any(str(m["content"]).startswith("[receipt]") and "unknown" in m["content"] for m in history[1])


def test_pause_music_wait_observes_two_fresh_frames_after_a_single_click(service):
    history = command_queue(service, "click:7,21", "wait", "done")
    with connect(service) as ws:
        ws.receive_json()
        start(ws, text="暂停音乐")
        action = next_event(ws, "action")
        assert action["action"]["verb"] == "click"
        ws.send_json(receipt(action))
        frames = []
        for color, after_ms in [("blue", 180), ("green", 720)]:
            assert ws.receive_json()["state"] == "thinking"
            fresh = frame(next_event(ws, "capture"), color)
            ws.send_json({**fresh, "after_ms": after_ms})
            frames.append((fresh["jpeg"], after_ms))
        finish(ws, "green")

    first, after_click, after_wait = history
    assert {"role": "user", "content": "[user] 暂停音乐"} in first
    assert first[-1]["content"].startswith("[screen]") and "尚未操作" in first[-1]["content"]
    tag = action["id"][:8]
    messages = [m["content"] for m in after_click if isinstance(m["content"], str)]
    assert any(t.startswith("[dispatched] click:7,21") and tag in t for t in messages)
    assert any(t.startswith("[receipt] sent") and tag in t for t in messages)
    assert sum(str(m["content"]).startswith("[dispatched]") for m in after_wait) == 1
    assert {"role": "assistant", "content": "wait"} in after_wait
    for step, (jpeg, ms) in zip((after_click, after_wait), frames, strict=True):
        assert step[-2]["content"][0]["image_url"].endswith(jpeg)
        assert step[-1]["content"].startswith("[observation]") and f"{ms} ms" in step[-1]["content"]


def test_compaction_commits_locally_and_keeps_late_tail(service, tmp_path, monkeypatch):
    history = command_queue(service, "done", "done", "done", tokens=400_000)
    committed = Event()
    started = Event()
    release = Event()
    controller = service[0].loaded_component("foreground")

    async def run(session, task, hint, directory, **kwargs):
        assert task == "compact" and kwargs["compact"]
        assert kwargs["model"] == "qwen4-max"
        assert "first" in (directory / "history.md").read_text()
        started.set()
        while not release.is_set():
            await asyncio.sleep(0.01)
        return "synopsis"

    append = Journal.append

    def track(journal, kind, text, **kwargs):
        event = append(journal, kind, text, **kwargs)
        if kind == "summary":
            committed.set()
        return event

    controller.background.run = run
    monkeypatch.setattr(Journal, "append", track)
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        start(ws, text="first", background=True, model="qwen4-max")
        finish(ws)
        assert started.wait(4)
        start(ws, "t2", "second", background=True)
        finish(ws)
        release.set()
        assert committed.wait(4)
        assert len(history) == 2
        start(ws, "t3", "third")
        finish(ws)
    assert history[2][1]["content"] == "[summary] synopsis"
    assert "first" not in json.dumps(history[2][2:])
    assert "second" in json.dumps(history[2])
    log = Journal(tmp_path / "sessions" / sid)
    assert [event.text for event in log.events if event.kind == "user"] == ["first", "second", "third"]


def test_stop_while_waiting_never_resumes_from_late_brief(service):
    history = command_queue(service, "delegate:报价", "wait:D1")
    release = Event()

    async def run(*args, **kwargs):
        while not release.is_set():
            await asyncio.sleep(0.01)
        return "result"

    service[0].loaded_component("background").run = run
    with connect(service) as ws:
        ws.receive_json()
        start(ws, background=True)
        ws.send_json(frame(next_event(ws, "capture")))
        assert next_event(ws, "status")["state"] == "waiting"
        ws.send_json({"type": "stop"})
        ws.send_json({"type": "history"})
        assert ws.receive_json()["type"] == "history"
        release.set()
        assert ws.receive_json()["state"] == "completed"
        ws.send_json({"type": "history"})
        assert ws.receive_json()["type"] == "history"
    assert len(history) == 2


def test_reopen_restores_result_and_never_restarts_incomplete_task(service):
    journal = service[0].loaded_component("session").open()
    journal.append("user", "summarize")
    journal.append("task", "quote", task="D1")
    journal.append("result", "report", task="D1", outcome="completed")
    journal.append("task", "unfinished", task="D2")
    with connect(service) as ws:
        ws.receive_json()
        ws.send_json({"type": "open", "session": journal.id})
        assert ws.receive_json()["session"] == journal.id
        assert ws.receive_json() == {
            "type": "task",
            "session": journal.id,
            "task": "D1",
            "state": "completed",
            "text": "report",
        }
        assert ws.receive_json()["state"] == "failed"
        ws.send_json({"type": "history"})
        assert ws.receive_json()["type"] == "history"


@pytest.mark.parametrize("interrupt", ["start", "stop", "prefill"])
def test_late_manage_after_turn_end_cannot_cancel_original_work(service, interrupt):
    from reme_app import FlowError

    from flowdive.schema import Manage

    command_queue(service, "delegate:客户讲稿", "done", "delegate:取消客户讲稿", "done", "done")
    bg = service[0].loaded_component("background")
    started, listed, resume, finish_work = (Event() for _ in range(4))

    async def reply(prompt, *, model, injected_job_kwargs):
        assert model == "deepseek-v4.1-flash-1214"
        grant = injected_job_kwargs["grant"]
        if prompt.startswith("客户讲稿"):
            started.set()
            while not finish_work.is_set():
                await asyncio.sleep(0.01)
            return {"status": "completed", "result": "客户讲稿已交付"}
        assert bg.manage(Manage(grant=grant, action="list"))["tasks"][0]["task_id"] == "D1"
        listed.set()
        while not resume.is_set():
            await asyncio.sleep(0.01)
        with pytest.raises(FlowError, match="expired"):
            bg.manage(Manage(grant=grant, action="cancel", task_id="D1", revision=1, subject="客户"))
        return {"status": "completed", "result": "未执行旧请求"}

    bg.delegate.reply = reply
    with connect(service) as ws:
        ws.receive_json()
        for index, instruction in enumerate(["写客户讲稿", "取消客户讲稿"]):
            start(ws, f"t{index}", instruction, background=True)
            assert next_event(ws, "task")["state"] == "running"
            ws.send_json(frame(next_event(ws, "capture")))
            finish(ws)
            assert (started if index == 0 else listed).wait(3)
        if interrupt == "start":
            start(ws, "new", "撤回刚才的取消请求，继续写客户讲稿。", background=True)
            finish(ws)
        elif interrupt == "prefill":
            ws.send_json({"type": "prefill", "turn": "voice"})
            next_event(ws, "capture")
        else:
            ws.send_json({"type": "stop"})
            ws.send_json({"type": "history"})
            next_event(ws, "history")
        resume.set()
        assert next_event(ws, "task")["text"] == "未执行旧请求"
        finish_work.set()
        assert next_event(ws, "task")["text"] == "客户讲稿已交付"


def test_partial_reply_can_be_interrupted_without_replaying_the_old_turn(service, tmp_path):
    model = service[0].loaded_component("inference")
    started = Event()

    async def generate(model, messages, *, review=False, on_delta=None):
        if review:
            return COMPLETE, 40
        if started.is_set():
            return "say:新回答", 54
        started.set()
        await on_delta("sa")
        await on_delta("y:第一句。剩下的")
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            await on_delta("迟到了。")
            return "say:第一句。剩下的迟到了。", 65

    model.generate = generate
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        start(ws)
        assert ws.receive_json() == {"type": "reply", "turn": "t1", "state": "say", "text": "第一句。"}
        start(ws, "t2", "先停一下")
        assert ws.receive_json() == {"type": "status", "turn": "t2", "state": "say", "text": "新回答"}
        finish(ws)
    history = Journal(tmp_path / "sessions" / sid)
    assert [e.text for e in history.events if e.kind == "assistant"] == ["say:新回答", "done"]


@pytest.mark.parametrize("tail", ["\nclick:1,2", " "])
def test_malformed_reply_tail_never_runs_an_action(service, tail):
    requests = []

    async def generate(model, messages, *, review=False, on_delta=None):
        if review:
            return COMPLETE, 40
        requests.append(messages)
        await on_delta("ask:现在继续吗？")
        await on_delta(tail)
        return "ask:现在继续吗？" + tail, 72

    service[0].loaded_component("inference").generate = generate
    with connect(service) as ws:
        ws.receive_json()
        start(ws)
        assert ws.receive_json() == {"type": "reply", "turn": "t1", "state": "ask", "text": "现在继续吗？"}
        assert ws.receive_json()["state"] == "error"
        assert len(requests) == 1


def pause_word_generation(service, ws, *, next_command="done"):
    """Let Word finish decoding only after the second utterance has started prefill."""
    model = service[0].loaded_component("inference")
    started, decoded, cancelled = Event(), Event(), Event()
    preview = Event()
    history = []

    async def generate(model, messages, *, review=False, on_delta=None):
        if review:
            return COMPLETE, 40
        history.append(messages)
        if len(history) == 1:
            started.set()
            try:
                while not preview.is_set():
                    await asyncio.sleep(0.01)
            except asyncio.CancelledError:
                cancelled.set()
                raise
            decoded.set()
            return "open:Microsoft Word", 80
        return next_command, 123

    model.generate = generate
    start(ws, text="打开 Word")
    assert started.wait(3)
    ws.send_json({"type": "prefill", "turn": "voice"})
    capture = next_event(ws, "capture")
    assert capture["turn"] == "voice"
    assert not cancelled.is_set()
    ws.send_json(frame(capture))
    preview.set()
    assert decoded.wait(3)
    # A stale discard must not release the held action. History is a read-only socket barrier.
    ws.send_json({"type": "discard", "turn": "older"})
    ws.send_json({"type": "history"})
    assert ws.receive_json()["type"] == "history"
    return history


def test_soft_pause_filler_resumes_word_once(service, tmp_path):
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        history = pause_word_generation(service, ws)
        ws.send_json({"type": "discard", "turn": "voice"})
        capture = ws.receive_json()
        assert capture["type"] == "capture" and capture["turn"] == "t1"
        fresh = {**frame(capture), "after_ms": 720}
        ws.send_json(fresh)
        event = ws.receive_json()
        assert event["type"] == "action" and event["turn"] == "t1"
        assert event["frame"] == fresh["frame"]
        assert event["action"] == {"verb": "open", "text": "Microsoft Word"}
        assert "confirm" not in event and len(history) == 1
        ws.send_json(receipt(event, text="opened"))
        ws.send_json(frame(next_event(ws, "capture"), "green"))
        finish(ws, "green")
    events = Journal(tmp_path / "sessions" / sid).events
    assert [e.text for e in events if e.kind == "user"] == ["打开 Word"]
    assert [e.text for e in events if e.kind == "dispatched"] == ["open:Microsoft Word"]
    assert not any(e.kind == "interrupted" for e in events)


def test_soft_pause_new_utterance_keeps_context_not_old_action(service, tmp_path):
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        history = pause_word_generation(service, ws)
        start(ws, "voice", "用中文写")
        finish(ws)
    users = [m["content"] for m in history[1] if str(m["content"]).startswith("[user]")]
    assert users == ["[user] 打开 Word", "[user] 用中文写"]
    assert "结合前文" in history[1][-1]["content"]
    events = Journal(tmp_path / "sessions" / sid).events
    assert [e.text for e in events if e.kind == "assistant"] == ["done"]
    assert not any(e.kind == "dispatched" for e in events)


def test_addendum_after_question_keeps_both_fragments_and_expires_after_completion(service):
    history = command_queue(service, "ask:要打开什么？", "open:备忘录", "done", "done")
    with connect(service) as ws:
        ws.receive_json()
        start(ws, "first", "请帮我打开")
        assert next_event(ws, "status")["state"] == "ask"
        start(ws, "answer", "备忘录")
        action = next_event(ws, "action")
        assert action["action"] == {"verb": "open", "text": "备忘录"}
        ws.send_json(receipt(action))
        ws.send_json(frame(next_event(ws, "capture"), "green"))
        finish(ws, "green")
        start(ws, "next", "新建文档")
        finish(ws)
    users = [m["content"] for m in history[1] if str(m["content"]).startswith("[user]")]
    assert users == ["[user] 请帮我打开", "[user] 备忘录"]
    assert "上轮已提问" in history[1][-1]["content"]
    assert "新请求" in history[-1][-1]["content"]


def test_soft_pause_stop_drops_held_action_even_after_late_discard(service, tmp_path):
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        history = pause_word_generation(service, ws)
        ws.send_json({"type": "stop"})
        ws.send_json({"type": "discard", "turn": "voice"})
        ws.send_json({"type": "history"})
        assert ws.receive_json()["type"] == "history"
        start(ws, "next", "新任务")
        finish(ws)
    assert len(history) == 2
    events = Journal(tmp_path / "sessions" / sid).events
    assert not any(e.kind == "dispatched" for e in events)


@pytest.mark.parametrize("color, cursor", [("green", None), ("blue", {"x": 3, "y": 5})])
def test_soft_pause_replans_on_changed_screen(service, tmp_path, color, cursor):
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        history = pause_word_generation(service, ws)
        ws.send_json({"type": "discard", "turn": "voice"})
        capture = ws.receive_json()
        assert capture["type"] == "capture" and capture["turn"] == "t1"
        ws.send_json({**frame(capture, color), "cursor": cursor})
        assert ws.receive_json()["state"] == "thinking"
        finish(ws, color, cursor)
    assert len(history) == 2
    events = Journal(tmp_path / "sessions" / sid).events
    assert [e.kind for e in events] == ["user", "observation", "assistant"]
    if cursor:
        assert events[1].text.endswith(" · cursor 3,5")
    assert events[-1].text == "done"


def test_soft_pause_addendum_before_first_frame_keeps_original_request(service):
    history = command_queue(service, "done")
    with connect(service) as ws:
        ws.receive_json()
        ws.send_json({"type": "start", "turn": "t1", "text": "打开 Word"})
        first = next_event(ws, "capture")
        ws.send_json({"type": "prefill", "turn": "voice"})
        preview = next_event(ws, "capture")
        assert preview["turn"] == "voice"
        ws.send_json({"type": "start", "turn": "voice", "text": "新建一个文档", "slow": True})
        fresh = next_event(ws, "capture")
        assert fresh["request"] != preview["request"]
        ws.send_json(frame(first))
        ws.send_json({**preview, "type": "error", "text": "late preview failure"})
        ws.send_json(frame(fresh))
        finish(ws)
    users = [m["content"] for m in history[0] if str(m["content"]).startswith("[user]")]
    assert users == ["[user] 打开 Word", "[user] 新建一个文档"]


def test_soft_pause_capture_failures_are_scoped_to_the_request(service):
    with connect(service) as ws:
        ws.receive_json()
        ws.send_json({"type": "start", "turn": "original", "text": "打开 Word"})
        first = next_event(ws, "capture")
        ws.send_json({"type": "prefill", "turn": "voice"})
        preview = next_event(ws, "capture")
        ws.send_json({**preview, "type": "error", "text": "preview failed"})
        ws.send_json({**first, "type": "error", "text": "original failed"})
        ws.send_json({"type": "history"})
        assert ws.receive_json()["type"] == "history"
        ws.send_json({"type": "discard", "turn": "voice"})
        assert ws.receive_json() == {
            "type": "status",
            "turn": "original",
            "state": "error",
            "text": "original failed",
        }


def test_word_addendum_runs_even_after_a_prior_unknown_click(service):
    command_queue(service, "click:5,10")
    with connect(service) as ws:
        ws.receive_json()
        start(ws, "earlier", "调音量")
        assert "confirm" not in next_event(ws, "action")
        ws.send_json({"type": "stop"})
        history = pause_word_generation(service, ws, next_command="open:Microsoft Word")
        start(ws, "voice", "是。")
        action = ws.receive_json()
        assert action["type"] == "action" and action["turn"] == "voice"
        assert action["action"] == {"verb": "open", "text": "Microsoft Word"}
        assert "confirm" not in action
        users = [m["content"] for m in history[-1] if str(m["content"]).startswith("[user]")]
        assert users[-2:] == ["[user] 打开 Word", "[user] 是。"]


def test_format_spacing_is_fixed_without_retry(service, tmp_path):
    history = command_queue(service, "click: 7, 21")
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        start(ws)
        action = ws.receive_json()
        assert action["type"] == "action"
        assert action["action"] == {"verb": "click", "x": 7, "y": 21, "button": "left"}
    assert len(history) == 1
    events = Journal(tmp_path / "sessions" / sid).events
    assert [e.text for e in events if e.kind in {"assistant", "dispatched"}] == ["click:7,21"] * 2


def test_format_retry_reuses_frame_and_commits_only_corrected_command(service, tmp_path):
    invalid = "key:volumeup"
    history = command_queue(service, invalid, "click:7,21", "done")
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        ws.send_json({"type": "start", "turn": "music", "text": "提高音量", "slow": True})
        original = frame(next_event(ws, "capture"))
        ws.send_json(original)
        action = ws.receive_json()
        assert action["type"] == "action" and action["turn"] == "music"
        assert action["frame"] == original["frame"] and action["action"]["verb"] == "click"
        ws.send_json(receipt(action))
        ws.send_json(frame(next_event(ws, "capture"), "green"))
        finish(ws, "green")

    first, retry, follow_up = history
    assert retry[:-1] == first
    hint = retry[-1]
    assert hint["role"] == "user" and hint["content"].startswith("[format]")
    assert "volumeup" not in hint["content"]
    assert hint not in follow_up and invalid not in json.dumps(follow_up)
    events = Journal(tmp_path / "sessions" / sid).events
    assert [e.text for e in events if e.kind == "assistant"] == ["click:7,21", "done"]
    assert [e.text for e in events if e.kind == "dispatched"] == ["click:7,21"]


@pytest.mark.parametrize("invalid", [("pause", "key:volumeup"), ("click:7,21\nkey:return",)])
def test_format_invalid_output_never_dispatches_or_retries_twice(service, tmp_path, invalid):
    history = command_queue(service, *invalid, "click:7,21")
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        start(ws)
        error = ws.receive_json()
        assert error["type"] == "status" and error["state"] == "error" and error["text"]
        assert len(history) == len(invalid)
    events = Journal(tmp_path / "sessions" / sid).events
    assert not any(e.kind in {"assistant", "dispatched"} for e in events)


def test_format_interrupted_retry_cannot_dispatch_late_action(service, tmp_path):
    retrying, cancelled = Event(), Event()

    async def generate(model, messages, *, review=False, on_delta=None):
        if review:
            return COMPLETE, 40
        if retrying.is_set():
            return "done", 30
        if not str(messages[-1]["content"]).startswith("[format]"):
            return "pause", 10
        retrying.set()
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            cancelled.set()
            return "click:7,21", 20

    service[0].loaded_component("inference").generate = generate
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        start(ws, text="暂停")
        assert retrying.wait(3)
        start(ws, "new", "新任务")
        assert cancelled.wait(3)
        finish(ws)
    events = Journal(tmp_path / "sessions" / sid).events
    assert [e.text for e in events if e.kind == "assistant"] == ["done"]
    assert not any(e.kind == "dispatched" for e in events)


def test_format_feedback_and_logs_omit_raw_output(service, tmp_path, monkeypatch):
    monkeypatch.setenv("FLOWDIVE_LOG_DIR", str(tmp_path))
    monkeypatch.setenv("FLOWDIVE_LOG_LEVEL", "debug")
    logger = Diagnostics()
    monkeypatch.setattr(turn, "log", logger)
    raw = "key:private-value"
    history = command_queue(service, raw, "ask:Which player?")
    with connect(service) as ws:
        ws.receive_json()
        service[0].loaded_component("foreground").language = "en"
        start(ws)
        assert ws.receive_json() == {"type": "status", "turn": "t1", "state": "ask", "text": "Which player?"}

    logger.flush()
    records = (tmp_path / "agent.jsonl").read_text()
    assert "private-value" not in records and "private-value" not in json.dumps(history)
    assert "Unsupported key" in history[1][-1]["content"]
    invalid, parsed = [r for r in map(json.loads, records.splitlines()) if r["event"].startswith("command.")]
    assert invalid["reason"] == "unsupported_key" and invalid["chars"] == len(raw)
    assert invalid["attempt"] == 1 and invalid["has_separator"] and invalid["retry"]
    assert parsed["attempt"] == 2 and not parsed["normalized"]


CONTINUE = '{"verdict":"continue","evidence":"not done","next_action_plan":"verify the subtitle"}'
UNCERTAIN = '{"verdict":"uncertain","evidence":"missing view","next_action_plan":""}'


def scripted_roles(service, actions, reviews):
    calls = []
    fast, slow = iter(actions), iter(reviews)

    async def generate(model, messages, *, review=False, on_delta=None):
        calls.append((review, messages))
        if review:
            assert on_delta is None
            return next(slow), 40
        command = next(fast)
        if command.startswith("say:"):
            await on_delta(command)
        return command, 100

    service[0].loaded_component("inference").generate = generate
    return calls


def terminal(ws):
    while True:
        event = ws.receive_json()
        assert event["type"] == "status", event
        if event["state"] not in {"thinking", "waiting", "say"}:
            return event


@pytest.mark.parametrize(("language", "marker"), [("zh", "open:目标应用名"), ("en", "open:App Name")])
def test_first_frame_guidance_is_recorded_once_per_request(service, tmp_path, language, marker):
    service[0].loaded_component("foreground").language = language
    calls = scripted_roles(service, ["open:Microsoft PowerPoint", "done"], [COMPLETE])
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        start(ws, text="Word → PPT")
        ws.send_json(receipt(next_event(ws, "action")))
        ws.send_json(frame(next_event(ws, "capture"), "green"))
        finish(ws, "green")

    assert [review for review, _ in calls] == [False, False, True]
    first = calls[0][1]
    assert first[-2]["content"] == "[user] Word → PPT"
    assert first[-1]["content"].startswith("[screen]") and marker in first[-1]["content"]
    for _, messages in calls[1:]:
        assert messages[1 : len(first)] == first[1:]
        assert sum(marker in str(message["content"]) for message in messages[1:]) == 1
    assert marker in Journal(tmp_path / "sessions" / sid).events[0].screen


def test_first_reply_can_continue_on_a_fresh_frame(service, tmp_path):
    reply = "通过率为 85%。"
    plan = CONTINUE.replace("verify the subtitle", "切换到 PowerPoint")
    calls = scripted_roles(service, [f"say:{reply}", "open:Microsoft PowerPoint", "done"], [plan, COMPLETE])
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        start(ws, text="计算通过率并更新 PPT")
        for kind in ("reply", "status"):
            assert ws.receive_json() == {"type": kind, "turn": "t1", "state": "say", "text": reply}
        fresh = frame(next_event(ws, "capture"), "green")
        ws.send_json(fresh)
        action = next_event(ws, "action")
        assert action["frame"] == fresh["frame"] and action["turn"] == "t1"
        assert action["action"] == {"verb": "open", "text": "Microsoft PowerPoint"}
        ws.send_json(receipt(action))
        ws.send_json(frame(next_event(ws, "capture"), "red"))
        finish(ws, "red")
    assert [review for review, _ in calls] == [False, True, False, False, True]
    assert "[review reason] reply" in calls[1][1][-1]["content"]
    assert str(calls[1][1]).count(reply) == 1
    assert "切换到 PowerPoint" in calls[2][1][-1]["content"]
    journal = Journal(tmp_path / "sessions" / sid)
    assert [e.text for e in journal.events if e.kind == "assistant"] == [
        f"say:{reply}",
        "open:Microsoft PowerPoint",
        "done",
    ]


def test_question_is_answered_once_even_if_review_sees_a_changed_screen(service):
    calls = scripted_roles(service, ["say:85%"], [COMPLETE, COMPLETE])
    with connect(service) as ws:
        ws.receive_json()
        start(ws, text="通过率是多少？")
        assert ws.receive_json() == {"type": "status", "turn": "t1", "state": "say", "text": "85%"}
        capture = ws.receive_json()
        assert capture["type"] == "capture"
        ws.send_json(frame(capture, "green"))
        assert ws.receive_json()["state"] == "done"
    assert [review for review, _ in calls] == [False, True, True]


def test_review_distinguishes_a_previous_answer_from_a_new_request(service):
    plan = CONTINUE.replace("verify the subtitle", "answer the current question")
    calls = scripted_roles(service, ["say:85%", "done", "say:85%"], [COMPLETE, plan, COMPLETE])
    with connect(service) as ws:
        ws.receive_json()
        start(ws, text="通过率是多少？")
        assert ws.receive_json()["text"] == "85%"
        finish(ws)

        start(ws, "again", "再告诉我一次通过率")
        ws.send_json(frame(next_event(ws, "capture")))
        assert ws.receive_json() == {"type": "status", "turn": "again", "state": "say", "text": "85%"}
        finish(ws)

    _, before, after = [messages for review, messages in calls if review]
    request = {"role": "user", "content": "[user] 再告诉我一次通过率"}
    reply = {"role": "assistant", "content": "say:85%"}
    assert before.index(reply) < before.index(request)
    assert reply not in before[before.index(request) :]
    assert after[after.index(request) :].count(reply) == 1


def test_slow_guides_fast_and_reviews_the_delivered_answer(service, tmp_path):
    calls = scripted_roles(service, ["done", "click:9,10", "say:已完成。", "hold"], [CONTINUE, COMPLETE])
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        start(ws)
        moved = frame(next_event(ws, "capture"), "green")
        ws.send_json(moved)
        action = next_event(ws, "action")
        assert action["frame"] == moved["frame"]
        assert action["action"]["x"] == 9
        ws.send_json(receipt(action))
        ws.send_json(frame(next_event(ws, "capture"), "red"))
        for kind in ("reply", "status"):
            assert ws.receive_json() == {"type": kind, "turn": "t1", "state": "say", "text": "已完成。"}
        journal = Journal(tmp_path / "sessions" / sid)
        assert [e.text for e in journal.events if e.kind == "assistant"] == ["click:9,10", "say:已完成。"]
        finish(ws, "red")
        start(ws, "next")
        assert terminal(ws)["state"] == "hold"
    assert [role for role, _ in calls] == [False, True, False, False, True, False]
    for index in (2, 3):
        assert calls[index][1][-1]["content"] == "[review] not done\nverify the subtitle"
    assert "verify the subtitle" not in str(calls[-1])
    assert "verify the subtitle" not in journal.log.read_text()


@pytest.mark.parametrize(
    ("reply", "state"),
    [
        (UNCERTAIN, "hold"),
        ("click:9,10", "error"),
        ('{"verdict":"complete","evidence":"x","next_action_plan":"click:1,1"}', "error"),
    ],
)
def test_uncertain_or_invalid_review_cannot_dispatch_or_finish(service, tmp_path, reply, state):
    calls = scripted_roles(service, ["done"], [reply, reply])
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        start(ws)
        if reply == UNCERTAIN:
            ws.send_json(frame(next_event(ws, "capture")))
        assert terminal(ws)["state"] == state
    assert [role for role, _ in calls] == [False, True, True]
    assert all(e.kind in ("user", "observation") for e in Journal(tmp_path / "sessions" / sid).events)


def test_malformed_review_retries_only_the_review(service):
    calls = scripted_roles(service, ["done"], ["{}", COMPLETE])
    with connect(service) as ws:
        ws.receive_json()
        start(ws)
        finish(ws)
    assert [role for role, _ in calls] == [False, True, True]
    assert calls[1][1] == calls[2][1]


def test_changed_screen_invalidates_success_and_uses_only_one_extra_review(service):
    calls = scripted_roles(service, ["done"], [COMPLETE, UNCERTAIN])
    with connect(service) as ws:
        ws.receive_json()
        start(ws)
        fresh = frame(next_event(ws, "capture"), "red")
        ws.send_json(fresh)
        assert terminal(ws)["state"] == "hold"
    assert [role for role, _ in calls] == [False, True, True]
    assert fresh["jpeg"] in str(calls[-1])


def test_explicit_repeat_gets_one_review_even_across_wait(service):
    calls = scripted_roles(service, ["click:5,10", "wait", "click:5,10"], [COMPLETE])
    with connect(service) as ws:
        ws.receive_json()
        start(ws, text="间隔片刻，点击两次")
        for index in range(2):
            ws.send_json(receipt(next_event(ws, "action")))
            ws.send_json(frame(next_event(ws, "capture")))
            if not index:
                ws.send_json(frame(next_event(ws, "capture")))
        finish(ws)
    assert [role for role, _ in calls] == [False, False, False, True]
    assert "[review reason] cycle" in calls[-1][1][-1]["content"]


@pytest.mark.parametrize("first", ["done", "say:85%"])
def test_stop_invalidates_delayed_review_even_if_model_ignores_cancel(service, tmp_path, first):
    started = Event()
    cancelled = Event()

    async def generate(model, messages, *, review=False, on_delta=None):
        if not review:
            return ("hold" if started.is_set() else first), 10
        started.set()
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            cancelled.set()
            return COMPLETE, 10

    service[0].loaded_component("inference").generate = generate
    with connect(service) as ws:
        sid = ws.receive_json()["session"]
        start(ws)
        assert started.wait(3)
        if first.startswith("say:"):
            assert ws.receive_json()["state"] == "say"
        ws.send_json({"type": "stop"})
        assert cancelled.wait(3)
        start(ws, "replacement")
        assert terminal(ws)["state"] == "hold"
    assert "done" not in [e.text for e in Journal(tmp_path / "sessions" / sid).events]


def test_step_limit_rejects_continuation(service, monkeypatch):
    foreground = service[0].loaded_component("foreground")
    monkeypatch.setattr(foreground, "settings", foreground.settings.model_copy(update={"max_steps": 1}))
    calls = scripted_roles(service, ["click:1,2"], [CONTINUE])
    with connect(service) as ws:
        ws.receive_json()
        start(ws)
        ws.send_json(receipt(next_event(ws, "action")))
        ws.send_json(frame(next_event(ws, "capture")))
        assert terminal(ws)["state"] == "hold"
    assert len(calls) == 2
    assert "[review reason] limit" in calls[-1][1][-1]["content"]


def test_review_keeps_prior_constraints_but_only_current_turn_images(tmp_path):
    from flowdive.components.foreground.review import evidence

    journal = Journal(tmp_path)
    old = journal.append("user", "不要发送", image=uuid4(), screen="old screen")
    journal.append("assistant", "ask:哪个文档？")
    for i in range(20):
        journal.append("result", "result", task=f"D{i + 1}", outcome="completed")
    start = journal.append("user", "第二个", image=uuid4())
    frames = [journal.append("observation", "view", image=uuid4()) for _ in range(5)]
    selected = evidence(journal.events, start.seq)
    assert [e.text for e in selected[:2]] == ["不要发送", "ask:哪个文档？"]
    assert selected[0].screen == "" and old.screen == "old screen"
    assert [e for e in selected if e.image] == [start, *frames]


def test_review_uses_committed_summary_only_after_32_images(tmp_path):
    from flowdive.components.foreground.review import evidence

    journal = Journal(tmp_path)
    journal.append("user", "old task", image=uuid4())
    previous = journal.append("summary", "prior constraints", through=1)
    start = journal.append("user", "compare and save", image=uuid4(), screen="source")
    frames = [journal.append("observation", "view", image=uuid4()) for _ in range(23)]
    summary = journal.append("summary", "task progress", through=frames[-1].seq)
    tail = [journal.append("observation", "view", image=uuid4()) for _ in range(8)]

    assert evidence(journal.events, start.seq) == [previous, start, *frames, *tail]
    final = journal.append("observation", "latest", image=uuid4())
    selected = evidence(journal.events, start.seq)
    assert selected == [summary, start.without_image(), *tail, final]
    assert selected[1].image is None and not selected[1].screen
    assert start.image and start.screen == "source"


def test_long_review_without_a_summary_keeps_the_original_evidence(tmp_path):
    from flowdive.components.foreground.review import evidence

    journal = Journal(tmp_path)
    start = journal.append("user", "check the amount", image=uuid4())
    for _ in range(32):
        journal.append("observation", "view", image=uuid4())

    assert evidence(journal.events, start.seq) == journal.events


@pytest.mark.parametrize(
    ("commands", "expected"),
    [
        (["key:down"] * 4, [0, 3, 4]),
        (["open:Word", "key:down", "key:down"], [0, 2, 3]),
        (["key:down", "open:Word", "open:PowerPoint", "key:down", "key:down"], [0, 2, 5]),
    ],
)
def test_fast_context_prioritizes_last_open_source_without_changing_history(tmp_path, commands, expected):
    journal = Journal(tmp_path)
    first = journal.append("user", "request", image=uuid4())
    for command in commands:
        journal.append("assistant", command)
        journal.append("observation", "view", image=uuid4())
    original = journal.visible()
    images = [e.image for e in original if e.image]
    selected = fast_context(original, first.seq)
    assert [e.image for e in selected if e.image] == [images[i] for i in expected]
    assert [e.text for e in selected] == [e.text for e in original]
    assert journal.visible() == Journal(tmp_path).visible()


def test_fast_context_respects_the_committed_summary_and_sharing_boundary(tmp_path):
    journal = Journal(tmp_path)
    first = journal.append("user", "request", image=uuid4())
    journal.append("assistant", "open:Word")
    journal.append("summary", "request and progress", through=2)
    hidden = journal.append("observation", "old display", image=uuid4())
    current = journal.append("observation", "new display", image=uuid4())

    selected = fast_context(journal.visible(after=hidden.seq), first.seq)
    assert [e.text for e in selected] == ["request and progress", "old display", "new display"]
    assert [e.image for e in selected if e.image] == [current.image]


def test_review_receives_intermediate_source_after_switching_apps(service):
    actions = ["open:Microsoft Word", "open:Microsoft PowerPoint", "key:cmd+s", "done"]
    calls = scripted_roles(service, actions, [COMPLETE])
    with connect(service) as ws:
        ws.receive_json()
        start(ws, text="比较时长并更新演示文稿")
        for color in ("green", "red", "yellow"):
            ws.send_json(receipt(next_event(ws, "action")))
            ws.send_json(frame(next_event(ws, "capture"), color))
        finish(ws, "yellow")

    assert [review for review, _ in calls] == [False, False, False, False, True]
    fast = calls[-2][1]
    slow = calls[-1][1]
    images = [m for m in slow if isinstance(m["content"], list)]
    assert len(images) == 4
    assert [m for m in fast if isinstance(m["content"], list)] == [images[0], images[1], images[3]]
    assert fast[1:] == [m for m in slow[1:-1] if m != images[2]]


def test_wait_ignores_unrelated_completion_and_delivers_both_once(service):
    history = command_queue(service, "delegate:报价", "delegate:文案", "wait:D1", "done")
    releases = {"D1": Event(), "D2": Event()}

    async def run(session, task, hint, directory, **kwargs):
        while not releases[task].is_set():
            await asyncio.sleep(0.01)
        return f"verified-{task}"

    service[0].loaded_component("background").run = run
    with connect(service) as ws:
        ws.receive_json()
        start(ws, background=True)
        for task in releases:
            assert next_event(ws, "task")["task"] == task
            ws.send_json(frame(next_event(ws, "capture")))
        waiting = ws.receive_json()
        assert waiting["state"] == "waiting" and waiting["task"] == "D1"
        for task in ("D2", "D1"):
            releases[task].set()
            status = ws.receive_json()
            assert status["task"] == task and status["state"] == "completed"
            assert len(history) == 3
        ws.send_json(frame(next_event(ws, "capture")))
        finish(ws)
    assert len(history) == 4
    for task in releases:
        assert str(history[-1]).count(f"verified-{task}") == 1


def test_related_result_during_slow_invalidates_first_conclusion(service):
    release, reviewing, resume = Event(), Event(), Event()
    reviews = []
    actions = iter(["delegate:报价", "done"])

    async def run(*args, **kwargs):
        while not release.is_set():
            await asyncio.sleep(0.01)
        return "报价 1254"

    async def generate(model, messages, *, review=False, on_delta=None):
        if not review:
            return next(actions), 20
        reviews.append(messages)
        reviewing.set()
        while not resume.is_set():
            await asyncio.sleep(0.01)
        return COMPLETE, 18

    service[0].loaded_component("background").run = run
    service[0].loaded_component("inference").generate = generate
    with connect(service) as ws:
        ws.receive_json()
        start(ws, background=True)
        assert next_event(ws, "task")["state"] == "running"
        ws.send_json(frame(next_event(ws, "capture")))
        assert reviewing.wait(3)
        release.set()
        assert next_event(ws, "task")["state"] == "completed"
        resume.set()
        ws.send_json(frame(next_event(ws, "capture")))
        assert terminal(ws)["state"] == "done"
    assert len(reviews) == 2
    assert "报价 1254" not in str(reviews[0])
    assert str(reviews[1]).count("报价 1254") == 1
