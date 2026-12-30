"""Foreground thresholds use measured Fast requests, independent of screenshot count."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from flowdive.components.foreground.desktop import Conversation, DesktopSettings
from flowdive.components.foreground.turn import Turn
from flowdive.components.session.local import Journal
from flowdive.schema import Start


def active_turn(tmp_path, *, allowed=True):
    controller = SimpleNamespace(
        settings=DesktopSettings(),
        language="zh",
        background=SimpleNamespace(run=AsyncMock(return_value="first summary")),
    )
    session = Conversation(controller, None, Journal(tmp_path))
    session.turn = "t"
    session.runner = asyncio.current_task()
    session.status = AsyncMock()
    session.latest_start = Start(type="start", turn="t", text="first", background=allowed)
    frame = SimpleNamespace(frame=str(uuid4()), width=1, height=1, cursor=None, after_ms=None)
    session.capture = AsyncMock(return_value=(frame, b"frame"))
    session.journal.append("user", "first")
    return Turn(session, session.latest_start, None)


def test_compaction_percentages():
    settings = DesktopSettings()
    assert (settings.context_window, settings.compact_tokens, settings.wait_tokens) == (
        1_000_000,
        400_000,
        900_000,
    )
    odd = DesktopSettings(context_window=1001)
    assert (odd.compact_tokens, odd.wait_tokens) == (401, 901)
    with pytest.raises(ValueError, match="compact_percent"):
        DesktopSettings(compact_percent=90, wait_percent=90)


async def test_compaction_uses_latest_fast_total_and_never_counts_frames(tmp_path):
    turn = active_turn(tmp_path)
    session = turn.session
    for _ in range(33):
        session.journal.append("observation", "screen", image=uuid4())
    turn.messages = AsyncMock(return_value=[])
    turn.controller.inference = SimpleNamespace(
        generate=AsyncMock(side_effect=[("wait", 390_000), ("wait", 399_999), ("wait", 0), ("wait", 400_000)])
    )
    for expected in [390_000, 399_999, 399_999, 400_000]:
        assert await turn.observe()
        assert not session.workers
        await turn.decide()
        assert session.tokens == expected
    session.maybe_compact()
    await session.workers["compact"]
    assert session.tokens == 400_000
    assert session.candidate and session.visible()[0].kind == "user"
    assert await turn.observe()
    assert [event.kind for event in session.visible()] == ["summary", "observation"]
    assert session.tokens == 0
    turn.controller.background.run.assert_awaited_once()


async def test_compaction_continues_until_wait_line_then_keeps_new_events(tmp_path):
    turn = active_turn(tmp_path)
    session = turn.session
    release = asyncio.Event()

    async def summarize(*args, **kwargs):
        await release.wait()
        return "first summary"

    async def status(state, text):
        assert state == "waiting"
        assert session.tokens == 900_000
        assert not session.workers["compact"].done()
        release.set()

    session.status.side_effect = status
    turn.controller.background.run.side_effect = summarize
    session.tokens = 400_000
    assert await turn.observe()
    job = session.workers["compact"]
    session.tokens = 899_999
    assert await turn.observe()
    session.status.assert_not_awaited()
    assert not job.done() and session.workers["compact"] is job
    session.journal.append("user", "do not submit")
    tail = session.visible()[1:]
    session.tokens = 900_000
    async with asyncio.timeout(5):
        assert await turn.observe()
    session.status.assert_awaited_once()
    turn.controller.background.run.assert_awaited_once()
    assert job.done() and session.tokens == 0
    assert session.visible()[0].through == 1
    assert session.visible()[1:-1] == tail
    assert Journal(tmp_path).events[0].text == "first"


@pytest.mark.parametrize("allowed", [False, True])
async def test_compaction_no_access_or_failure_holds_without_replaying(tmp_path, allowed):
    turn = active_turn(tmp_path, allowed=allowed)
    session = turn.session
    turn.controller.background.run.side_effect = TimeoutError
    session.tokens = 900_000
    assert not await turn.observe()
    assert session.status.await_args.args[0] == "hold"
    session.capture.assert_not_awaited()
    assert session.tokens == 900_000 and session.visible()[0].text == "first"
    session.maybe_compact()
    if allowed:
        assert session.workers["compact"].done()
        turn.controller.background.run.assert_awaited_once()
    else:
        assert not session.workers


@pytest.mark.parametrize("revoke", [False, True])
async def test_compaction_discards_revoked_or_superseded_candidate(tmp_path, revoke):
    session = active_turn(tmp_path).session
    session.tokens = 400_000
    session.maybe_compact()
    await session.workers["compact"]
    assert session.candidate
    if revoke:
        session.latest_start = None
    else:
        session.journal.append("summary", "another summary", through=1)
    before = session.visible()
    session.commit_candidate()
    assert session.visible() == before and session.candidate is None
