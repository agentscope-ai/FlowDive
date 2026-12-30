"""Offline checks for the native endpoint, worker isolation and shutdown."""

import asyncio
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from flowdive_vllm import plugin
from flowdive_vllm.service import Service
from flowdive_vllm.state import Fault


@pytest.mark.parametrize("entry", ["plugin", "worker"])
def test_native_entry_points_load_independently(entry):
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
import flowdive_vllm

assert flowdive_vllm.__all__ == []
assert not {"flowdive_vllm.plugin", "flowdive_vllm.worker", "fastapi", "PIL"} & sys.modules.keys()
if sys.argv[1] == "worker":
    from flowdive_vllm.worker import VisionWorker

    assert VisionWorker.__module__ == "flowdive_vllm.worker"
    assert not {"flowdive_vllm.plugin", "fastapi", "PIL"} & sys.modules.keys()
else:
    from flowdive_vllm.plugin import FlowDivePlugin, check_version

    assert FlowDivePlugin.__module__ == check_version.__module__ == "flowdive_vllm.plugin"
    assert "flowdive_vllm.worker" not in sys.modules
assert not {"vllm", "torch", "flowdive", "flowllm", "reme", "reme_app"} & sys.modules.keys()
""",
            entry,
        ],
        check=True,
    )


def test_plugin_requires_the_pinned_engine_and_one_registration(monkeypatch):
    entry = SimpleNamespace(load=lambda: plugin.FlowDivePlugin)
    entries = [entry]
    monkeypatch.setattr(plugin, "entry_points", lambda **kwargs: entries)
    monkeypatch.setattr(plugin, "version", lambda name: plugin.VLLM_BASE)
    plugin.check_version()
    entries.append(entry)
    with pytest.raises(RuntimeError, match="exactly one"):
        plugin.check_version()
    monkeypatch.setattr(plugin, "version", lambda name: "unverified")
    with pytest.raises(RuntimeError, match="Expected vllm"):
        plugin.check_version()


async def test_plugin_state_is_per_application_and_can_restart(monkeypatch):
    endpoint = plugin.FlowDivePlugin()
    args = SimpleNamespace(api_key=None)
    first = SimpleNamespace(openai_serving_chat=object())
    second = SimpleNamespace(openai_serving_chat=object())
    monkeypatch.setattr(plugin, "check_version", lambda: None)
    monkeypatch.delenv("VLLM_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="VLLM_API_KEY"):
        await endpoint.init_state(object(), first, args)
    assert not hasattr(first, "flowdive")
    await endpoint.stop(first)

    monkeypatch.setenv("VLLM_API_KEY", "demo")
    for state in (first, second):
        await endpoint.init_state(object(), state, args)
        await endpoint.start(state)
    try:
        timer = first.flowdive._collector
        await endpoint.start(first)
        assert first.flowdive._collector is timer
        await asyncio.gather(endpoint.stop(first), endpoint.stop(first))
        assert timer.cancelled()
        assert not second.flowdive._collector.cancelled()
        await endpoint.start(first)
        assert not first.flowdive.stopped
        assert not first.flowdive._collector.cancelled()
    finally:
        await endpoint.stop(first)
        await endpoint.stop(second)


async def test_shutdown_releases_all_scopes_even_when_abort_fails():
    engine = AsyncMock()
    engine.abort.side_effect = RuntimeError("abort failed")
    entered = asyncio.Event()

    async def observe(*args):
        entered.set()
        await asyncio.Event().wait()

    engine.observe.side_effect = observe
    service = Service(engine, "demo")
    await service.start()
    registry = service.registry
    active = registry.begin(("first", "screen"), "active", True)
    queued = registry.begin(("second", "screen"), "queued", True)

    async def receive():
        return [item async for item in service.stream(active, ("none", [], None))]

    async with asyncio.timeout(3):
        request = asyncio.create_task(receive())
        await entered.wait()
        with pytest.raises(RuntimeError, match="abort failed"):
            await service.stop()
        assert await request == []
        await service.stop()

    assert active.state == queued.state == "cancelled"
    assert not registry.scopes
    engine.abort.assert_awaited_once_with(active)
    assert {call.args[0] for call in engine.forget.await_args_list} == {
        active.scope,
        queued.scope,
    }
    await service.start()
    try:
        with pytest.raises(Fault, match="scope_closed"):
            registry.begin(active.scope, "new", True)
    finally:
        await service.stop()


async def test_disconnect_closes_the_native_chat_stream():
    engine = AsyncMock()
    closed = asyncio.Event()

    async def generate():
        try:
            yield "data: partial\n\n"
            yield "data: [DONE]\n\n"
        finally:
            closed.set()

    engine.generate.return_value = generate()
    service = Service(engine, "demo")
    job = service.registry.begin(("owner", "scope"), "id", False)
    stream = service.stream(job, {})
    assert await anext(stream) == "data: partial\n\n"
    await stream.aclose()
    assert closed.is_set()
    engine.abort.assert_awaited_once_with(job)
    assert job.state == "cancelled"
