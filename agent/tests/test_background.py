"""Use real ReMe grants and job dispatch with a local model stand-in."""

import asyncio
import sys
from pathlib import Path

import pytest
from reme_app import Application, register
from reme_app.components.agent_wrapper import BaseAgentWrapper

from flowdive.components.background import codex
from flowdive.steps import manage, read_material


@register("preview")
class Preview(BaseAgentWrapper):
    _CALL_OPTIONS = BaseAgentWrapper._CALL_OPTIONS | {"model"}

    async def _reply_stream(self, inputs, **options):
        tools = {tool.name: tool for tool in options["bound_tools"]}
        result = await self.answer(inputs, tools)
        yield self._reply_end(self._reply_result(session_id="mock", raw={}, result=result), "turn")


class FlowPreview(Application):
    app_name = "flowdive"
    backends = (sys.modules[__name__], codex, manage, read_material)


@pytest.fixture
async def pool(tmp_path):
    wrappers = {
        name: {"backend": "preview", "settings": {"isolated": True, "job_tools": tools}}
        for name, tools in (("delegate", ["manage", "read_material"]), ("compact", ["read_material"]))
    }
    async with FlowPreview(
        workspace={"root": str(tmp_path)},
        components={
            "agent_wrapper": wrappers,
            "background": {
                "default": {
                    "backend": "codex_background",
                    "settings": {"concurrency": 2},
                    "refs": {"delegate": "delegate", "compact": "compact"},
                }
            },
        },
        jobs={
            name: {"expose": False, "steps": [{"backend": name + "_step"}]}
            for name in ("manage", "read_material")
        },
    ) as app:
        yield await app.component("background")


def snapshot(tmp_path: Path, task: str) -> Path:
    path = tmp_path / task / "v1"
    (path / "materials").mkdir(parents=True)
    (path / "history.md").write_text(f"User request {task}")
    return path


async def test_material_grants_and_artifacts(pool, tmp_path):
    root = snapshot(tmp_path, "D1")
    secret = tmp_path / "outside"
    secret.write_text("external")
    (root / "materials" / "alias").symlink_to(secret)
    (root / "materials" / "pic.jpg").write_bytes(b"jpeg")
    (root / "materials" / "table.csv").write_text("甲" * read_material.PAGE + "乙")
    captured = []

    async def answer(prompt, tools):
        assert set(tools) == {"read_material", "manage"}
        tool = tools["read_material"]
        captured.append(tool)
        assert "grant" not in tool.schema()["properties"]
        with pytest.raises(ValueError):
            await tool.invoke({"grant": "fake", "path": "history.md"})
        assert (await tool.invoke({"path": "history.md"})).answer == "User request D1"
        for path in ("materials/alias", "materials/../history.md", str(secret), "attempt-1/out/result.md"):
            assert not (await tool.invoke({"path": path})).success
        image = await tool.invoke({"path": "materials/pic.jpg"})
        assert image.metadata["tool_content"][1][0]["image_url"].startswith("data:image/jpeg;base64,")
        first = await tool.invoke({"path": "materials/table.csv"})
        assert "next offset=" in first.answer
        assert (
            await tool.invoke({"path": "materials/table.csv", "offset": read_material.PAGE})
        ).answer == "乙"
        return "summary\n---\ntable"

    pool.delegate.answer = answer
    brief = await pool.run("s", "D1", "compare", root)
    output = root / "attempt-1/out"
    assert brief == (output / "result.md").read_text()
    assert (output / "artifact.md").read_text() == "table"
    with pytest.raises(PermissionError):
        await captured[0].invoke({"path": "history.md"})


async def test_concurrency_and_cancel_cleanup(pool, tmp_path):
    seen = asyncio.Queue()
    stopping, release = asyncio.Event(), asyncio.Event()

    async def answer(prompt, tools):
        await seen.put(prompt.splitlines()[0])
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            stopping.set()
            await release.wait()
            return "late answer"

    async def summary(prompt, tools):
        assert set(tools) == {"read_material"}
        return "memory"

    pool.delegate.answer = answer
    pool.compact.answer = summary
    tasks = [
        asyncio.create_task(pool.run("s", name, name, snapshot(tmp_path, name)))
        for name in ("D1", "D2", "D3", "D4")
    ]
    assert [await seen.get(), await seen.get()] == ["D1", "D2"]
    root = snapshot(tmp_path, "compact")
    assert await pool.run("s", "compact", "archive", root, compact=True) == "memory"
    assert (root / "summary.md").read_text() == "memory"
    with pytest.raises(ValueError, match="Duplicate"):
        await pool.run("s", "D1", "again", root)
    assert pool.cancel("s", "D3")
    assert pool.cancel("s", "D1")
    await stopping.wait()
    assert seen.empty()
    release.set()
    assert await asyncio.wait_for(seen.get(), 2) == "D4"
    assert not (tmp_path / "D1/v1/attempt-1").exists()
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def test_manage_sees_only_other_live_delegates_in_session(pool, tmp_path):
    started = asyncio.Queue()

    async def answer(prompt, tools):
        if prompt.startswith("manage"):
            tool = tools["manage"]
            found = (await tool.invoke({"action": "list"})).answer
            assert [row["task_id"] for row in found["tasks"]] == ["D1"]
            op = {"action": "cancel", "task_id": "D1", "revision": 1, "subject": "报价"}
            for fields in ({"revision": 2}, {"task_id": "D2"}, {"subject": "猜测"}):
                assert not (await tool.invoke({**op, **fields})).success
            assert (await tool.invoke(op)).answer["status"] == "cancelling"
            return "requested"
        await started.put(prompt)
        await asyncio.Future()

    pool.delegate.answer = pool.compact.answer = answer
    current = asyncio.create_task(pool.run("s", "D1", "对比报价", snapshot(tmp_path, "D1")))
    compact = asyncio.create_task(pool.run("s", "compact", "archive", snapshot(tmp_path, "C"), compact=True))
    await started.get()
    await started.get()
    # The other session is queued behind this workspace's two active delegates.
    manager = asyncio.create_task(
        pool.run("s", "D2", "manage", snapshot(tmp_path, "D2"), user_text="取消报价")
    )
    other = asyncio.create_task(pool.run("other", "D3", "报价", snapshot(tmp_path, "D3")))
    assert await manager == "requested"
    with pytest.raises(asyncio.CancelledError):
        await current
    assert not compact.done() and not other.done()
    compact.cancel()
    other.cancel()
    await asyncio.gather(compact, other, return_exceptions=True)


async def test_update_changes_snapshot_and_suppresses_late_answer(pool, tmp_path):
    started = asyncio.Event()

    async def answer(prompt, tools):
        if prompt.startswith("manage"):
            tool = tools["manage"]
            await tool.invoke({"action": "list"})
            update = await tool.invoke(
                {"action": "update", "task_id": "D1", "subject": "报价", "revision": 1}
            )
            assert update.answer["status"] == "updating"
            return "requested"
        if "v2" in prompt:
            assert "报价改成未税" in (await tools["read_material"].invoke({"path": "history.md"})).answer
            assert (await tools["read_material"].invoke({"path": "materials/quotes.csv"})).answer == "data"
            return "new price"
        started.set()
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            return "old price"

    pool.delegate.answer = answer
    first = snapshot(tmp_path, "D1")
    (first / "materials/quotes.csv").write_text("data")
    worker = asyncio.create_task(pool.run("s", "D1", "报价", first))
    await started.wait()
    await pool.run("s", "D2", "manage", snapshot(tmp_path, "D2"), user_text="报价改成未税")
    assert await asyncio.wait_for(worker, 2) == "new price"
    assert not (first / "attempt-1").exists()
    assert (first.parent / "v2/attempt-1/out/result.md").read_text() == "new price"


@pytest.mark.parametrize("user_text", ["检查报价进度", "先别取消报价", "取消那一个"])
async def test_model_hint_alone_cannot_authorize_a_change(pool, tmp_path, user_text):
    started = asyncio.Event()

    async def answer(prompt, tools):
        if prompt.startswith("取消报价"):
            tool = tools["manage"]
            await tool.invoke({"action": "list"})
            response = await tool.invoke(
                {"action": "cancel", "task_id": "D1", "revision": 1, "subject": "报价"}
            )
            assert not response.success
            return "Which task?"
        started.set()
        await asyncio.Future()

    pool.delegate.answer = answer
    target = asyncio.create_task(pool.run("s", "D1", "报价", snapshot(tmp_path, "D1")))
    await started.wait()
    await pool.run("s", "D2", "取消报价", snapshot(tmp_path, "D2"), user_text=user_text)
    assert not target.cancelling()
    target.cancel()
    await asyncio.gather(target, return_exceptions=True)


@pytest.mark.parametrize("error", [ConnectionError, TimeoutError])
async def test_delegate_does_not_replay_side_effects(pool, tmp_path, error):
    calls = []

    async def answer(prompt, tools):
        calls.append(prompt)
        raise error

    pool.delegate.answer = answer
    directory = snapshot(tmp_path, "D1")
    with pytest.raises(error):
        await pool.run("s", "D1", "write", directory)
    assert len(calls) == 1
    assert not (directory / "attempt-1").exists()


async def test_read_only_compaction_retries_with_a_fresh_grant(pool, tmp_path):
    grants = []

    async def answer(prompt, tools):
        grants.append(tools["read_material"].injected_job_kwargs["grant"])
        if len(grants) == 1:
            raise ConnectionError
        return "finished"

    pool.compact.answer = answer
    directory = snapshot(tmp_path, "C")
    assert await pool.run("s", "compact", "summarize", directory, compact=True) == "finished"
    assert len(set(grants)) == 2
    assert (directory / "summary.md").read_text() == "finished"


async def test_empty_completion_never_becomes_a_summary(pool, tmp_path):
    async def answer(prompt, tools):
        return " "

    pool.compact.answer = answer
    path = snapshot(tmp_path, "C")
    with pytest.raises(ValueError, match="Invalid Codex output"):
        await pool.run("s", "compact", "summarize", path, compact=True)
    assert not (path / "summary.md").exists()


@pytest.mark.parametrize("api_key", ["local-responses-fixture", ""])
async def test_codex_sdk_against_loopback_responses(tmp_path, monkeypatch, api_key):
    """Exercise both real SDK roles, routing all model calls to a scripted local endpoint."""
    import json
    import os
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    pytest.importorskip("openai_codex")
    from flowdive import FlowDive

    for key in list(os.environ):
        if key not in {"PATH", "TMPDIR", "LANG"}:
            monkeypatch.delenv(key)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("FLOWDIVE_HOME", str(tmp_path / "app"))
    monkeypatch.setenv("FLOWDIVE_API_KEY", api_key)
    monkeypatch.setenv("FLOWDIVE_MODEL", "team/vision")
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.path == "/v1/responses"
            calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            n = len(calls)
            if n in {1, 4}:
                item = {
                    "type": "function_call",
                    "name": "flowdive_read_material",
                    "call_id": f"c{n}",
                    "arguments": json.dumps({"path": "history.md"}),
                }
            elif n == 2:
                item = {
                    "type": "function_call",
                    "name": "flowdive_manage",
                    "call_id": "c2",
                    "arguments": json.dumps({"action": "list"}),
                }
            else:
                item = {
                    "type": "message",
                    "id": f"m{n}",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": f"Result {n}"}],
                }
            response = {
                "id": f"r{n}",
                "status": "completed",
                "output": [item],
                "usage": {"input_tokens": 3, "output_tokens": 4, "total_tokens": 7},
            }
            frames = [
                ("response.created", {"response": {"id": response["id"]}}),
                ("response.output_item.done", {"output_index": 0, "item": item}),
                ("response.completed", {"response": response}),
            ]
            data = "".join(
                f"event: {event}\ndata: {json.dumps({'type': event, **body})}\n\n" for event, body in frames
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        endpoint = f"http://127.0.0.1:{server.server_port}/v1"
        monkeypatch.setenv("FLOWDIVE_BASE_URL", endpoint)
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            async with asyncio.timeout(45), FlowDive() as app:
                bg = await app.component("background")
                assert bg.delegate.settings.sandbox == "full-access" and bg.delegate.settings.ephemeral
                assert bg.compact.settings.sandbox == "read-only" and bg.compact.settings.isolated
                sdk = bg.delegate.app_server
                assert sdk is bg.compact.app_server and sdk.settings.base_url == endpoint
                assert sdk.settings.api_key == (api_key or "local")
                inference = (await app.component("inference")).settings
                assert inference.base_url == endpoint
                assert inference.api_key.get_secret_value() == api_key
                assert await bg.run("s", "D1", "compare", snapshot(tmp_path, "D1")) == "Result 3"
                summary = await bg.run(
                    "s", "compact", "save", snapshot(tmp_path, "C"), compact=True, model="qwen4-max"
                )
                assert summary == "Result 5"
        finally:
            server.shutdown()

    assert len(calls) == 5
    assert [call["model"] for call in calls] == ["team/vision"] * 3 + ["qwen4-max"] * 2
    for call in calls:
        assert call["reasoning"]["effort"] == "xhigh"
        for tool in call["tools"]:
            if tool.get("name", "").startswith("flowdive_"):
                assert "grant" not in tool["parameters"]["properties"]
    for call in calls[:3]:
        names = {tool.get("name") for tool in call["tools"]}
        assert {"flowdive_read_material", "flowdive_manage", "exec_command"} <= names
    for call in calls[3:]:
        assert [tool.get("name") for tool in call["tools"]] == ["flowdive_read_material"]
    assert calls[1]["input"][-1]["output"] == "User request D1"
    assert json.loads(calls[2]["input"][-1]["output"]) == {"tasks": []}
    assert calls[4]["input"][-1]["output"] == "User request C"


@pytest.mark.parametrize(
    "text,action,subject,expected",
    [
        ("取消客户讲稿", "cancel", "客户", "D1"),
        ("请帮我把客户讲稿取消。", "cancel", "客户讲稿", "D1"),
        ("不要把客户讲稿取消", "cancel", "客户", None),
        ("请不要再把客户讲稿取消！", "cancel", "客户", None),
        ("取消客户讲稿吗？", "cancel", "客户", None),
        ("是否要取消客户讲稿", "cancel", "客户", None),
        ("取消客户讲稿，算了不要取消", "cancel", "客户", None),
        ("保留客户讲稿，只取消内部讲稿", "cancel", "客户", None),
        ("保留客户讲稿，只取消内部讲稿", "cancel", "内部", "D2"),
        ("保留客户讲稿，只取消客户讲稿", "cancel", "客户", None),
        ("取消讲稿", "cancel", "客户", None),
        ("取消讲稿", "cancel", "讲稿", None),
        ("取消 D10", "cancel", "D1", None),
        ("保留客户讲稿任务，只取消D1", "cancel", "D1", None),
        ("保留D1任务，只取消客户讲稿", "cancel", "客户讲稿", None),
        ("取消客户讲稿任务", "cancel", "客户讲稿任务", "D1"),
        ("取消 D10", "cancel", "D10", "D10"),
        ("取消D1任务", "cancel", "D1", "D1"),
        ("把内部讲稿改成客户讲稿", "update", "客户", None),
        ("把内部讲稿改成客户讲稿", "update", "内部", "D2"),
        ("取消客户讲稿", "update", "客户", None),
        ("Please cancel D1.", "cancel", "D1", "D1"),
        ("Don't cancel D1", "cancel", "D1", None),
        ("Cancel D10 instead of D1", "cancel", "D1", None),
        ("Update D1 to match D10", "update", "D1", "D1"),
        ("Update D1 to match D10", "update", "D10", None),
        ("cancel draft", "cancel", "draft", None),
    ],
)
def test_explicit_target(text, action, subject, expected):
    from flowdive.components.background.intent import explicit_target

    titles = {"D1": "起草客户讲稿", "D2": "写内部讲稿", "D10": "overdraft"}
    assert explicit_target(text, action, subject, titles) == expected


@pytest.mark.parametrize("action,text", [("cancel", "取消报价"), ("update", "报价改成未税")])
async def test_superseded_manager_can_read_but_cannot_mutate(pool, tmp_path, action, text):
    started, closed = asyncio.Event(), asyncio.Event()

    async def answer(prompt, tools):
        if prompt.startswith("manage"):
            tool = tools["manage"]
            await tool.invoke({"action": "list"})
            closed.set()
            result = await tool.invoke({"action": action, "task_id": "D1", "revision": 1, "subject": "报价"})
            assert not result.success
            assert (await tool.invoke({"action": "list"})).answer["tasks"][0]["status"] == "running"
            return "expired"
        started.set()
        await asyncio.Future()

    pool.delegate.answer = answer
    target = asyncio.create_task(pool.run("s", "D1", "报价", snapshot(tmp_path, "D1")))
    try:
        await started.wait()
        assert (
            await pool.run("s", "D2", "manage", snapshot(tmp_path, "D2"), user_text=text, edits_closed=closed)
            == "expired"
        )
        assert not target.cancelling()
    finally:
        target.cancel()
        await asyncio.gather(target, return_exceptions=True)
