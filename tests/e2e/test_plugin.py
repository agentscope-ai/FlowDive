"""Check the standalone H20 research API without any dependency on the Mac app."""

import json
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from PIL import Image


class Engine:
    def __init__(self):
        self.received = []

    async def observe(self, job, mode, messages):
        self.received.append(messages)
        return {"prefix_tokens": None if mode == "none" else 33}

    async def generate(self, job, body):
        self.received.append(body["messages"])

        async def chunks():
            yield 'data: {"choices":[{"delta":{"content":"show:2,3"},"finish_reason":"stop"}]}\n\n'
            yield 'data: {"choices":[],"usage":{"total_tokens":48}}\n\n'
            yield "data: [DONE]\n\n"

        return chunks()

    async def forget(self, scope):
        pass


@pytest.mark.asyncio
async def test_plugin_prefill_generate_eviction_and_release(monkeypatch):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root / "server"))
    from flowdive_vllm.plugin import FlowDivePlugin
    from flowdive_vllm.service import Service

    app, plugin, engine = FastAPI(), FlowDivePlugin(), Engine()
    plugin.attach_router(app)
    service = app.state.flowdive = Service(engine, "demo")
    image = BytesIO()
    Image.new("RGB", (16, 16), "blue").save(image, "JPEG")
    jpeg = image.getvalue()
    scope, frame = str(uuid4()), str(uuid4())
    headers = {
        "Authorization": "Bearer demo",
        "X-FD-Session": str(uuid4()),
        "X-FD-Scope": scope,
    }
    meta = {
        "frame_id": frame,
        "model": "Qwen4-35B-A3B-FP8",
        "prefill": "image_end",
        "reasoning_effort": "none",
        "messages": [{"role": "system", "content": "test"}],
    }
    upload = {
        "meta": (None, json.dumps(meta), "application/json"),
        "frame": ("frame.jpg", jpeg, "image/jpeg"),
    }
    body = {
        "model": meta["model"],
        "stream": True,
        "max_tokens": 20,
        "stream_options": {"include_usage": True},
        "reasoning_effort": "none",
        "messages": [
            *meta["messages"],
            {
                "role": "user",
                "content": [{"type": "image_url", "uuid": frame, "image_url": None}],
            },
        ],
    }

    await plugin.start(app.state)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://h20.test",
            headers=headers,
        ) as client:

            async def post(path, **kwargs):
                return await client.post(
                    path, headers={"X-Request-Id": str(uuid4())}, **kwargs
                )

            assert (await post("/observe", files=upload)).is_success
            assert "show:2,3" in (await post("/v1/chat/completions", json=body)).text
            assert engine.received[-2] == engine.received[-1]
            service.registry.frames.clear()
            assert (await post("/v1/chat/completions", json=body)).status_code == 409
            assert (await post("/observe", files=upload)).is_success
            assert "show:2,3" in (await post("/v1/chat/completions", json=body)).text
            assert (
                await client.delete(
                    "/scopes/" + scope, headers={"X-Request-Id": str(uuid4())}
                )
            ).is_success
            assert not service.registry.frames
            assert (await post("/v1/chat/completions", json=body)).status_code == 410
            assert len(engine.received) == 4
    finally:
        await plugin.stop(app.state)
