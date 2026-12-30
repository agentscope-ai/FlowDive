import json

import httpx
import pytest

from bench.check_wire import ARCHIVE, validate
from bench.wire import events, verdict


def read_archive():
    return [json.loads(line) for line in ARCHIVE.read_text().splitlines()]


def test_transport_records():
    rows = read_archive()
    groups = validate(rows)
    assert len(rows) == 192
    assert sum(r["chat_new"] for r in groups["frame", "ready75"]) == 0
    assert sum(r["chat_new"] for r in groups["frame", "cut75"]) == 8
    assert all(r["state"] == "finished" for r in groups["interrupt", "one"])
    assert all(r["state"] == "cancelled" for r in groups["occupied", "four"])


def test_score_coordinates_and_ocr_separately():
    assert verdict("click:320,368|4312", "stop", 0, "4321") == {
        "button": "correct",
        "digits": False,
    }
    assert verdict("click:320,368|4312", "stop", 1, "4312") == {
        "button": "wrong",
        "digits": True,
    }
    assert verdict("click:320,368|4312", "length", 0, "4312") == {
        "button": "invalid",
        "digits": False,
    }


@pytest.mark.parametrize(
    "fault",
    [
        "repeat",
        "missing",
        "stale",
        "timing",
        "credit",
        "pending",
        "upload",
        "occupied",
        "late",
    ],
)
def test_bad_observation(fault):
    rows = read_archive()
    frame = next(r for r in rows if r.get("arm") == "ready75")
    other = next(r for r in rows if r["kind"] == "occupied")
    lead = next(r for r in rows if r["kind"] == "lead")
    if fault == "repeat":
        rows.append(frame)
    elif fault == "missing":
        rows.pop()
    elif fault == "stale":
        frame["code"] = "0000"
    elif fault == "timing":
        frame["first_ms"] = frame["done_ms"] + 1
    elif fault == "credit":
        frame["answer"] = "invalid"
    elif fault == "pending":
        other["state"] = "cancel_requested"
    elif fault == "upload":
        frame["obs"]["registered_ms"] = frame["start_ms"] + 1
    elif fault == "occupied":
        other["before_ms"] = 0
    elif fault == "late":
        lead["user_ms"] += 30
    with pytest.raises(ValueError):
        validate(rows)


class Stream(httpx.AsyncByteStream):
    def __init__(self, done):
        self.done = done
        self.drained = False

    async def __aiter__(self):
        yield b'data: {"event":"completed"}\n\n'
        if self.done:
            yield b"data: [DONE]\n\n"
        self.drained = True


@pytest.mark.parametrize("drain", [True, False])
async def test_done_then_release(drain):
    stream = Stream(True)
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, stream=stream))
    ) as c:
        req = c.build_request("POST", "http://localhost/observe")
        assert [r async for r in events(c, req, drain=drain)] == [
            {"event": "completed"},
            None,
        ]
    assert stream.drained is drain


async def test_partial_stream_is_not_success():
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, stream=Stream(False))
        )
    ) as c:
        req = c.build_request("POST", "http://localhost/observe")
        with pytest.raises(ValueError, match="Missing end"):
            async for _ in events(c, req):
                pass
