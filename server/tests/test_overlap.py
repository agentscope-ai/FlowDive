"""Exercise interleavings without model access or desktop effects."""

import asyncio
import json

import httpx
import pytest

from bench import overlap as lab


def test_actions_are_single_complete_and_on_target():
    assert lab.judge("click:320,368", "stop", False) == "correct"
    assert lab.judge("click:960,368", "stop", False) == "wrong"
    assert lab.judge("click:170,268", "stop", False) == "outside"
    assert lab.judge("click:640,368", "stop", False) == "outside"
    for text in [
        "click:320,368\ndone",
        "click:320,368 click:960,368",
        "click:-1,0",
        "click:320,",
    ]:
        assert lab.judge(text, "stop", False) == "invalid"
    assert lab.judge("click:320,368", "length", False) == "invalid"


class Events(httpx.AsyncByteStream):
    def __init__(self, events):
        self.events = events

    async def __aiter__(self):
        async for data in self.events:
            if data is not None:
                yield ("data: " + json.dumps(data) + "\n\n").encode()
            else:
                yield b"data: [DONE]\n\n"


def delta(text, stop=None):
    return dict(choices=[dict(delta=dict(content=text), finish_reason=stop)])


class Race:
    def __init__(self, mode, policy, change):
        self.mode = mode
        self.policy = policy
        self.change = change
        self.chat_count = 0
        self.rid = None
        self.release = asyncio.Event()
        self.cancelled = False
        self.closed = False

    async def observation(self):
        yield dict(event="frame_registered")
        if self.policy != "wait":
            await self.release.wait()
        if not self.cancelled:
            yield dict(event="completed")
            yield None

    async def generating(self):
        yield delta("click")
        await self.release.wait()
        # A buffered chunk may arrive even after an acknowledgement.
        yield delta(":320,368", "stop")
        if not self.cancelled:
            yield None

    async def current(self):
        yield delta("click:960,368", "stop")
        yield dict(
            usage=dict(
                prompt_tokens=1031,
                prompt_tokens_details=dict(cached_tokens=0),
                completion_tokens=10,
            )
        )
        yield None

    async def handle(self, req):
        path = req.url.path
        if path.startswith("/requests/"):
            assert self.policy == "cancel" and path == "/requests/" + self.rid
            if self.cancelled:
                return httpx.Response(200, json={"state": "cancelled"})
            self.cancelled = True
            self.release.set()
            return httpx.Response(202, json={"state": "cancel_requested"})
        if path.startswith("/scopes/"):
            self.closed = True
            return httpx.Response(204)
        if path == "/observe":
            self.rid = req.headers["X-Request-Id"]
            return httpx.Response(200, stream=Events(self.observation()))
        assert path == "/v1/chat/completions"
        self.chat_count += 1
        if self.mode == "generate" and self.chat_count == 1:
            self.rid = req.headers["X-Request-Id"]
            return httpx.Response(200, stream=Events(self.generating()))
        body = json.loads(req.content)
        if self.change or self.mode == "direct":
            url = body["messages"][-1]["content"][0]["image_url"]["url"]
            assert url.endswith("cmlnaHQ=")
        if self.policy != "cancel":
            self.release.set()
        return httpx.Response(200, stream=Events(self.current()))


@pytest.mark.parametrize(
    "mode,change,policy",
    [(m, c, p) for flag in (False, True) for m, c, p, d in lab.plans(flag) if d == 0],
)
async def test_races(monkeypatch, mode, change, policy):
    monkeypatch.setattr(lab.smoke, "session", lab.smoke.ident(), raising=False)
    race = Race(mode, policy, change)
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(race.handle), base_url="http://test"
    ) as client:
        row = await asyncio.wait_for(
            lab.trial(
                client, [b"left", b"right"], 1, "short", mode, change, policy, 0, True
            ),
            2,
        )
    assert race.closed
    assert row["result"] == "correct"
    if policy == "cancel":
        assert row["ack"] == "cancel_requested" and row["state"] == "cancelled"
    if mode == "generate":
        assert row["late"] == 1 and row["old_eligible"] == 0
        assert row["old_result"] == ("incomplete" if policy == "cancel" else "correct")
        if policy == "cancel":
            assert row["after_ack"] == 1


@pytest.mark.parametrize("interrupt", [False, True])
def test_matrix_audit(interrupt):
    from bench.check_overlap import validate

    rows = []
    for size in ("short", "cross"):
        for mode, change, policy, delay in lab.plans(interrupt):
            rows.append(
                dict(
                    index=len(rows),
                    rep=0,
                    right=0,
                    size=size,
                    mode=mode,
                    change=int(change),
                    policy=policy,
                    delay=delay,
                    inline=1,
                    result="correct",
                    stop="stop",
                    sent_ms=2,
                    first_ms=3,
                    complete_ms=4,
                    old_end_ms=1,
                    state="finished",
                    ack="skip",
                    old_eligible=0,
                    old_decision_ms=1,
                )
            )
    assert len(rows) == (16 if interrupt else 102)
    validate(rows, 1, interrupt)
    with pytest.raises(ValueError, match="Missing"):
        validate(rows[:-1], 1, interrupt)
    with pytest.raises(ValueError, match="Duplicate"):
        validate(rows + rows[:1], 1, interrupt)
    if interrupt:
        rows[0]["old_eligible"] = 1
        with pytest.raises(ValueError, match="obsolete"):
            validate(rows, 1, interrupt)


async def test_completed_observation_is_not_cancelled(monkeypatch):
    monkeypatch.setattr(lab.smoke, "session", lab.smoke.ident(), raising=False)
    race = Race("image_end", "cancel", True)
    race.release.set()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(race.handle), base_url="http://test"
    ) as client:
        row = await lab.trial(
            client,
            [b"left", b"right"],
            1,
            "short",
            "image_end",
            True,
            "cancel",
            10,
            True,
        )
    assert not race.cancelled and row["ack"] == "skip" and row["state"] == "finished"
    assert row["old_end_ms"] <= 0 and row["result"] == "correct"
