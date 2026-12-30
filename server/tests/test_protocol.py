import asyncio
import json
import re
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from flowdive_vllm.engine import image_cut
from flowdive_vllm.plugin import FlowDivePlugin
from flowdive_vllm.service import Service
from flowdive_vllm.state import Fault, MODEL, Registry
from flowdive_vllm.worker import WarmImages
from smoke import picture


def uid():
    return str(uuid4())


class Engine:
    def __init__(self):
        self.seen = []
        self.aborted = []
        self.wait = None

    async def observe(self, job, mode, messages):
        self.seen.append(messages)
        if self.wait:
            await self.wait.wait()
        return {"prefix_tokens": None if mode == "none" else 300}

    async def abort(self, job):
        self.aborted.append(job.engine_id)

    async def forget(self, scope):
        pass

    async def generate(self, job, body):
        self.seen.append(body["messages"])

        async def result():
            yield "data: [DONE]\n\n"

        return result()


@pytest.fixture
async def api():
    app = FastAPI()

    @app.post("/v1/chat/completions")
    async def native():
        return {"native": True}

    plugin = FlowDivePlugin()
    plugin.attach_router(app)
    engine = Engine()
    app.state.flowdive = Service(engine, "demo")
    await plugin.start(app.state)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            yield client, engine
    finally:
        await plugin.stop(app.state)


def headers():
    return {
        "Authorization": "Bearer demo",
        "X-FD-Session": uid(),
        "X-FD-Scope": uid(),
        "X-Request-Id": uid(),
    }


def files(fid, mode="image_end", color="blue"):
    meta = dict(model=MODEL, prefill=mode)
    if fid:
        meta["frame_id"] = fid
    if mode != "none":
        meta.update(
            reasoning_effort="none", messages=[{"role": "system", "content": "test"}]
        )
    result = {"meta": (None, json.dumps(meta), "application/json")}
    if color:
        result["frame"] = ("frame.jpg", picture(color), "image/jpeg")
    return result


def body(fid):
    msg = [
        {
            "role": "user",
            "content": [{"type": "image_url", "uuid": fid, "image_url": None}],
        }
    ]
    return dict(
        model=MODEL,
        stream=True,
        reasoning_effort="none",
        max_tokens=10,
        stream_options={"include_usage": True},
        messages=msg,
    )


async def test_documented_image_round_trip(api):
    client, engine = api
    guide = (Path(__file__).parents[1] / "docs/api.md").read_text(encoding="utf-8")

    def example(endpoint):
        section = guide.split(f"## POST {endpoint}\n", 1)[1].split("\n## ", 1)[0]
        payload = re.search(r"^```json\n(.*?)\n```$", section, re.MULTILINE | re.DOTALL)
        assert payload, f"Missing JSON example for {endpoint}"
        return payload[1]

    observe = example("/observe")
    chat = example("/v1/chat/completions")

    h = headers()
    upload = {
        "meta": (None, observe, "application/json"),
        "frame": ("frame.jpg", picture("blue"), "image/jpeg"),
    }
    response = await client.post("/observe", headers=h, files=upload)
    assert response.status_code == 200 and "frame_registered" in response.text
    h["X-Request-Id"] = uid()
    reply = await client.post("/v1/chat/completions", headers=h, json=json.loads(chat))
    assert reply.status_code == 200 and "[DONE]" in reply.text
    assert engine.seen[0][-1]["content"][0] == engine.seen[1][-1]["content"][0]


async def test_observe_reuse_and_scope_close(api):
    client, engine = api
    h, fid = headers(), uid()
    assert (await client.post("/v1/chat/completions", json={})).json()["native"]
    response = await client.post("/observe", headers=h, files=files(fid))
    assert response.status_code == 200
    assert (
        response.text.index("frame_registered")
        < response.text.index("completed")
        < response.text.index("[DONE]")
    )
    assert (
        await client.post("/observe", headers=h, files=files(fid))
    ).status_code == 409
    chat = await client.post(
        "/v1/chat/completions", headers={**h, "X-Request-Id": uid()}, json=body(fid)
    )
    assert chat.status_code == 200 and "[DONE]" in chat.text
    assert engine.seen[0][-1] == engine.seen[1][-1]
    assert engine.seen[0][-1]["content"][0]["uuid"] != fid
    other = await client.post("/v1/chat/completions", headers=headers(), json=body(fid))
    assert other.json()["error"]["code"] == "frame_missing"
    replacement = await client.post(
        "/observe", headers={**h, "X-Request-Id": uid()}, files=files(fid, color="red")
    )
    assert replacement.json()["error"]["code"] == "frame_conflict"
    for _ in range(2):
        assert (
            await client.delete("/scopes/" + h["X-FD-Scope"], headers=h)
        ).status_code == 204
    assert (
        await client.post("/observe", headers=h, files=files(fid))
    ).status_code == 410


@pytest.mark.parametrize("mode", ["none", "history_end"])
async def test_modes(api, mode):
    client, engine = api
    h = headers()
    form = files(uid(), mode) if mode == "none" else files(None, mode, None)
    response = await client.post("/observe", headers=h, files=form)
    assert "completed" in response.text
    assert ("frame_registered" in response.text) == (mode == "none")


@pytest.mark.parametrize("count,status", [(31, 200), (32, 422)])
async def test_image_end_and_chat_count_the_current_frame(api, count, status):
    client, engine = api
    h, fid = headers(), uid()

    def fresh():
        return {**h, "X-Request-Id": uid()}

    assert (
        await client.post("/observe", headers=h, files=files(fid))
    ).status_code == 200
    # The cap counts blocks even when every turn references the same registered frame.
    form = files(fid, color=None)
    meta = json.loads(form["meta"][1])
    meta["messages"].extend(body(fid)["messages"] * count)
    form["meta"] = (None, json.dumps(meta), "application/json")
    prefill = await client.post("/observe", headers=fresh(), files=form)
    chat = body(fid)
    chat["messages"] = meta["messages"] + chat["messages"]
    result = await client.post("/v1/chat/completions", headers=fresh(), json=chat)
    assert prefill.status_code == result.status_code == status
    if status == 422:
        assert prefill.json()["error"]["code"] == "context_limit"
        assert result.json()["error"]["code"] == "context_limit"
        assert len(engine.seen) == 1
    # History-only prefill still has room for all 32 images.
    meta.pop("frame_id")
    meta["prefill"] = "history_end"
    form["meta"] = (None, json.dumps(meta), "application/json")
    assert (
        await client.post("/observe", headers=fresh(), files=form)
    ).status_code == 200


async def test_cancel(api):
    client, engine = api
    h, fid = headers(), uid()
    engine.wait = asyncio.Event()
    task = asyncio.create_task(client.post("/observe", headers=h, files=files(fid)))
    async with asyncio.timeout(3):
        while not engine.seen:
            await asyncio.sleep(0.001)
    url = "/requests/" + h["X-Request-Id"]
    assert (await client.delete(url, headers=headers())).status_code == 404
    assert (await client.delete(url, headers=h)).status_code in (200, 202)
    response = await task
    assert "completed" not in response.text
    assert len(engine.aborted) == 1
    assert (await client.delete(url, headers=h)).json()["state"] == "cancelled"


async def test_invalid_input(api):
    client, engine = api
    assert (await client.post("/observe", files=files(uid()))).status_code == 401
    assert (await client.delete("/requests/" + uid())).status_code == 401
    assert (await client.delete("/scopes/" + uid())).status_code == 401
    assert (
        await client.post(
            "/observe", headers=headers(), files=files(uid(), "history_end")
        )
    ).status_code == 400
    invalid = files(uid())
    invalid["frame"] = ("evil.jpg", b"not a jpeg", "image/jpeg")
    assert (
        await client.post("/observe", headers=headers(), files=invalid)
    ).status_code == 415
    bad = body(uid())
    bad["messages"][0]["content"][0]["image_url"] = {"url": "https://invalid.invalid/"}
    assert (
        await client.post("/v1/chat/completions", headers=headers(), json=bad)
    ).status_code == 415
    assert not engine.seen


def test_evicted_frame():
    r, fid, scope = Registry(), uid(), (uid(), uid())
    frame, _ = r.frame(scope, fid, picture("blue"))
    frame.seen -= 301
    r.collect()
    with pytest.raises(Fault, match="frame_missing"):
        r.frame(scope, fid)
    with pytest.raises(Fault, match="frame_conflict"):
        r.frame(scope, fid, picture("red"))
    assert r.frame(scope, fid, picture("blue"))[0].media_id != frame.media_id


def test_image_cut_checks_last_image_end():
    prompt = dict(
        prompt_token_ids=[1, 8, 9, 2, 8, 9, 3, 4],
        mm_placeholders={
            "image": [SimpleNamespace(offset=i, length=1) for i in (1, 4)]
        },
    )
    assert image_cut(prompt, 9) == [1, 8, 9, 2, 8, 9]
    with pytest.raises(Fault):
        image_cut(prompt, 7)


def test_worker_transfer():
    cache = SimpleNamespace(
        encoder_outputs={}, mm_features={"q": [SimpleNamespace(identifier="img")]}
    )
    runner = SimpleNamespace(
        encoder_cache=cache, prepare_mm_inputs=lambda scheduled: scheduled
    )
    warm = WarmImages(runner)
    warm.items["img"] = ("scope", float("inf"), 42)
    runner.prepare_mm_inputs({"q": [0]})
    assert cache.encoder_outputs == {"img": 42}
    assert not warm.items
    warm.expire("scope")
    assert cache.encoder_outputs == {"img": 42}


def test_replacement_only_allows_prefix_before_image(monkeypatch):
    import smoke

    monkeypatch.setattr(
        smoke, "tokens", lambda prompt, generate: [1] * 64 + [248056] * 920
    )
    smoke.check_replacement([], {"prompt_tokens_details": {"cached_tokens": 64}})
    with pytest.raises(AssertionError):
        smoke.check_replacement([], {"prompt_tokens_details": {"cached_tokens": 128}})


async def test_interrupt_rejects_late_action_while_next_request_completes(api):
    client, engine = api
    old = headers()
    new = {**old, "X-Request-Id": uid()}
    old_sent, abort_started, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    old_ids = []

    async def generate(job, payload):
        async def chunks():
            if job.rid == old["X-Request-Id"]:
                old_ids.append(job.engine_id)
                yield 'data: {"text":"click"}\n\n'
                old_sent.set()
                try:
                    await release.wait()
                except asyncio.CancelledError:
                    # A provider may still flush the rest of an obsolete command.
                    yield 'data: {"text":":320,368"}\n\n'
            else:
                yield 'data: {"text":"click:960,368"}\n\n'
            yield "data: [DONE]\n\n"

        return chunks()

    async def abort(job):
        engine.aborted.append(job.engine_id)
        abort_started.set()
        await release.wait()

    engine.generate = generate
    engine.abort = abort
    url = "/v1/chat/completions"
    cancel = "/requests/" + old["X-Request-Id"]
    payload = {**body(uid()), "messages": [{"role": "user", "content": "test"}]}
    async with asyncio.timeout(3), asyncio.TaskGroup() as group:
        first = group.create_task(client.post(url, headers=old, json=payload))
        await old_sent.wait()
        cancellation = group.create_task(client.delete(cancel, headers=old))
        await abort_started.wait()
        try:
            current = await client.post(url, headers=new, json=payload)
            assert current.status_code == 200
            assert "click:960,368" in current.text and "[DONE]" in current.text
            assert not cancellation.done()
        finally:
            release.set()
    assert cancellation.result().status_code in (200, 202)
    assert engine.aborted == old_ids and len(old_ids) == 1
    assert "click" in first.result().text
    assert "320,368" not in first.result().text and "[DONE]" not in first.result().text
    assert (await client.delete(cancel, headers=old)).json()["state"] == "cancelled"
