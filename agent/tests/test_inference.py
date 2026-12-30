import asyncio
import json

import httpx
import pytest

from flowdive.components.inference import InferenceError, Responses
from flowdive.components.inference.responses import ResponsesSettings

MODEL = "deepseek-v4.1-flash-1214"
HISTORY = [{"role": "system", "content": "请操作"}]
IMAGE = {"type": "input_image", "image_url": "data:image/jpeg;base64,YWJj"}
MESSAGES = [*HISTORY, {"role": "user", "content": [IMAGE, {"type": "input_text", "text": "Hello"}]}]


@pytest.mark.parametrize(
    "url",
    [
        "/v1",
        "ftp://example.com",
        "https://a:b@example.com/v1",
        "https://example.com/v1?version=1",
        "https://example.com/v1#fragment",
    ],
)
def test_invalid_base_url_is_rejected_before_launch(url):
    with pytest.raises(ValueError, match="FLOWDIVE_BASE_URL"):
        ResponsesSettings(base_url=url)


def packet(text):
    return {"type": "response.output_text.delta", "delta": text}


def completed(text, *, total=0, extra=()):
    message = {
        "type": "message",
        "role": "assistant",
        "status": "completed",
        "content": [{"type": "output_text", "text": text}],
    }
    return {
        "type": "response.completed",
        "response": {
            "status": "completed",
            "output": [*extra, message],
            "usage": {"total_tokens": total},
        },
    }


def stream(*events):
    def encode(event):
        return event if isinstance(event, str) else json.dumps(event)

    return httpx.Response(200, text="".join("data: " + encode(event) + "\n\n" for event in events))


@pytest.fixture
def install(monkeypatch):
    original = httpx.AsyncClient

    def setup(handler, **settings):
        monkeypatch.setattr(
            httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(handler), **kw)
        )
        return Responses(settings={"api_key": "dummy", **settings})

    return setup


@pytest.mark.parametrize("review", [False, True])
async def test_same_model_separate_roles(install, review):
    received = []

    async def on_delta(text):
        received.append(text)

    def handle(request):
        assert request.headers["Authorization"] == "Bearer dummy"
        assert request.url.path == "/compatible-mode/v1/responses"
        body = json.loads(request.content)
        assert body["model"] == MODEL and body["input"] == MESSAGES
        assert body["reasoning"]["effort"] == ("high" if review else "none")
        assert body["stream"] and not body["store"]
        assert "messages" not in body and "enable_thinking" not in body
        assert body.get("text") == ({"format": {"type": "json_object"}} if review else None)
        return stream(
            {"type": "response.reasoning_text.delta", "delta": "private"},
            packet("done"),
            completed("done", total=321, extra=[{"type": "reasoning"}]),
        )

    async with install(handle) as client:
        assert await client.generate(MODEL, MESSAGES, review=review, on_delta=on_delta) == ("done", 321)
    assert received == ([] if review else ["done"])


@pytest.mark.parametrize(
    "events",
    [
        [packet("done")],
        [packet("done"), "[DONE]"],
        [packet("done"), {"type": "response.incomplete"}],
        [packet("done"), {"type": "response.failed", "response": {"error": {"code": "failed"}}}],
        [packet("done"), {"type": "error", "code": "rejected"}],
        [packet("done"), completed("click:1,1")],
        [completed("done"), packet("say:hi")],
        [completed("done"), completed("done")],
        [completed("done"), "[DONE]", "garbage"],
        [completed("done", extra=[{"type": "function_call"}])],
        [{"type": "response.output_item.done", "item": {"type": "function_call"}}, completed("click:1,1")],
        [completed("done", extra=[{"type": "message"}])],
        [completed("")],
        [{"choices": []}, "[DONE]"],
    ],
)
async def test_only_complete_single_responses(install, events):
    async with install(lambda _: stream(*events)) as client:
        with pytest.raises(InferenceError):
            await client.generate(MODEL, MESSAGES)


async def test_incomplete_message_never_dispatches_even_if_response_completed(install):
    event = completed("click:1,1")
    event["response"]["output"][0]["status"] = "incomplete"
    async with install(lambda _: stream(event)) as client:
        with pytest.raises(InferenceError, match="incomplete_generation"):
            await client.generate(MODEL, MESSAGES)


@pytest.mark.parametrize(
    "changes",
    [{"error": {"code": "internal_error"}}, {"incomplete_details": {"reason": "max_output_tokens"}}],
)
async def test_conflicting_completion_never_dispatches(install, changes):
    event = completed("click:1,1")
    event["response"].update(changes)
    async with install(lambda _: stream(packet("click:1,1"), event)) as client:
        with pytest.raises(InferenceError):
            await client.generate(MODEL, MESSAGES)


@pytest.mark.parametrize("mismatch", ["response", "delta", "message", "text", None])
async def test_one_response_and_one_text_item(install, mismatch):
    final = completed("click:1,1")
    final["response"].update(id="r2" if mismatch == "response" else "r1", error=None)
    final["response"]["output"][0]["id"] = "m2" if mismatch == "message" else "m1"
    events = [
        {"type": "response.created", "response": {"id": "r1"}},
        dict(packet("click:"), item_id="m1"),
        dict(packet("1,1"), item_id="m2" if mismatch == "delta" else "m1"),
        {
            "type": "response.output_text.done",
            "item_id": "m1",
            "text": "done" if mismatch == "text" else "click:1,1",
        },
        final,
    ]
    async with install(lambda _: stream(*events)) as client:
        if mismatch is None:
            assert await client.generate(MODEL, MESSAGES) == ("click:1,1", 0)
        else:
            with pytest.raises(InferenceError):
                await client.generate(MODEL, MESSAGES)


@pytest.mark.parametrize("usage,total", [("bad", 0), ({"total_tokens": 51, "input_tokens_details": [1]}, 51)])
async def test_invalid_usage_metadata_does_not_hide_a_valid_reply(install, usage, total):
    event = completed("say:Hi")
    event["response"]["usage"] = usage
    async with install(lambda _: stream(event)) as client:
        assert await client.generate(MODEL, MESSAGES) == ("say:Hi", total)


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
    async with Responses() as client:
        with pytest.raises(InferenceError, match="missing_api_key"):
            await client.generate(MODEL, MESSAGES)


async def test_invalid_stream_closes_transport_before_returning(install):
    closed = asyncio.Event()

    class Invalid(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield stream(packet("click:1,1"), {"type": "response.incomplete"}).content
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
            yield stream(packet("第二句"), completed("say:第一句。第二句", total=43), "[DONE]").content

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


async def test_keyless_local_responses(install):
    def handle(request):
        assert "Authorization" not in request.headers
        assert request.url.path == "/v1/responses"
        assert json.loads(request.content)["model"] == "team/vision"
        return stream(packet("done"), completed("done"))

    async with install(handle, base_url="http://127.0.0.1:8080/v1/", api_key="") as client:
        assert await client.generate("team/vision", MESSAGES) == ("done", 0)
