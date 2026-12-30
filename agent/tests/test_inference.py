import asyncio
import json

import httpx
import pytest

from flowdive.components.inference import Bailian, InferenceError

MODEL = "deepseek-v4.1-flash-1214"
HISTORY = [{"role": "system", "content": "请操作"}]
IMAGE = {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,YWJj"}}
MESSAGES = [*HISTORY, {"role": "user", "content": [IMAGE, {"type": "text", "text": "Hello"}]}]


def packet(text, reason=None):
    return {"choices": [{"index": 0, "delta": {"content": text}, "finish_reason": reason}]}


def stream(*events):
    def encode(event):
        return event if isinstance(event, str) else json.dumps(event)

    return httpx.Response(200, text="".join("data: " + encode(event) + "\n\n" for event in events))


@pytest.fixture
def install(monkeypatch):
    original = httpx.AsyncClient

    def setup(handler):
        monkeypatch.setattr(
            httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(handler), **kw)
        )
        return Bailian(settings={"api_key": "dummy"})

    return setup


@pytest.mark.parametrize("review", [False, True])
async def test_same_model_separate_roles(install, review):
    received = []

    async def on_delta(text):
        received.append(text)

    def handle(request):
        assert request.headers["Authorization"] == "Bearer dummy"
        assert request.url.path == "/compatible-mode/v1/chat/completions"
        body = json.loads(request.content)
        assert body["model"] == MODEL and body["messages"] == MESSAGES
        assert body["enable_thinking"] is review
        assert body["temperature"] == (0.2 if review else 0.1)
        assert ("response_format" in body) is review
        return stream(
            {"choices": [{"delta": {"reasoning_content": "private"}}]},
            packet("done", "stop"),
            {"choices": [], "usage": {"total_tokens": 321}},
            "[DONE]",
        )

    async with install(handle) as client:
        assert await client.generate(MODEL, MESSAGES, review=review, on_delta=on_delta) == ("done", 321)
    assert received == ([] if review else ["done"])


@pytest.mark.parametrize(
    "events",
    [
        [packet("done", "stop")],
        [packet("done"), "[DONE]"],
        [packet("done", "length"), "[DONE]"],
        [packet("done", "stop"), packet("say:hi", "stop"), "[DONE]"],
        [packet("done", "stop"), {"error": {"code": "generation_rejected"}}, "[DONE]"],
        [packet("done", "stop"), "[DONE]", "garbage"],
        [{"choices": []}, "[DONE]"],
        [
            {"choices": [{"delta": {"tool_calls": [{}], "content": "done"}, "finish_reason": "stop"}]},
            "[DONE]",
        ],
    ],
)
async def test_only_complete_single_responses(install, events):
    async with install(lambda _: stream(*events)) as client:
        with pytest.raises(InferenceError):
            await client.generate(MODEL, MESSAGES)


@pytest.mark.parametrize("status,code", [(401, "InvalidApiKey"), (429, "RateLimit"), (500, "InternalError")])
async def test_failed_request_never_replays(install, status, code):
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(status, json={"error": {"code": code, "message": "private"}})

    async with install(handle) as client:
        with pytest.raises(InferenceError, match=code) as exc:
            await client.generate(MODEL, MESSAGES)
    assert exc.value.status == status and len(requests) == 1


async def test_cancellation_closes_stream(install):
    started, closed = asyncio.Event(), asyncio.Event()

    class Pending(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield stream(packet("click:")).content
            started.set()
            await asyncio.Future()

        async def aclose(self):
            closed.set()

    async with install(lambda _: httpx.Response(200, stream=Pending())) as client:
        task = asyncio.create_task(client.generate(MODEL, MESSAGES))
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert closed.is_set()


async def test_missing_credentials_do_not_prevent_launch():
    async with Bailian() as client:
        with pytest.raises(InferenceError, match="missing_api_key"):
            await client.generate(MODEL, MESSAGES)


async def test_invalid_stream_closes_transport_before_returning(install):
    closed = asyncio.Event()

    class Invalid(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield stream(packet("click:1,1", "length")).content
            await asyncio.Event().wait()

        async def aclose(self):
            closed.set()

    async with install(lambda _: httpx.Response(200, stream=Invalid())) as client:
        with pytest.raises(InferenceError, match="incomplete_generation"):
            await client.generate(MODEL, MESSAGES)
        assert closed.is_set()


async def test_sentence_arrives_before_generation_finishes(install):
    first, finish = asyncio.Event(), asyncio.Event()
    received = []

    class Reply(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield stream(packet("sa"), packet("y:第一句。")).content
            await finish.wait()
            yield stream(
                packet("第二句", "stop"), {"choices": [], "usage": {"total_tokens": 43}}, "[DONE]"
            ).content

    async def on_delta(text):
        received.append(text)
        if text.endswith("。"):
            first.set()

    def handle(request):
        return httpx.Response(200, stream=Reply())

    async with install(handle) as client:
        pending = asyncio.create_task(client.generate(MODEL, MESSAGES, on_delta=on_delta))
        await asyncio.wait_for(first.wait(), 2)
        assert not pending.done()
        assert "".join(received) == "say:第一句。"
        finish.set()
        assert await pending == ("say:第一句。第二句", 43)
