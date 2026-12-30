"""Offline receipt ordering for one quoted amount and its replacement."""

import asyncio
from dataclasses import replace
from itertools import permutations
import json
import os
from shutil import copytree

import pytest

from bench.delegate_gate import Gate, Slots
from bench.delegate_replay import Sheet
from bench.delegate_revision import ARCHIVE, NEW, RUN, check, folder


def schedules():
    # O old receipt, R old worker exits, P old resume, A old dispatch attempt.
    # S supersede, N new receipt, W new dispatch. A is only attempted after S.
    edges = ("OR", "OP", "PA", "SA", "SN", "NW")
    return [
        "".join(order)
        for order in permutations("ORPSNWA")
        if all(order.index(x) < order.index(y) for x, y in edges)
    ]


def test_coverage():
    orders = schedules()
    assert len(orders) == 99
    assert sum(s.index("N") < s.index("O") for s in orders) == 15
    assert sum(s.index("P") < s.index("S") for s in orders) == 18
    assert sum(s.index("W") < s.index("O") for s in orders) == 3
    assert sum(s.index("O") < s.index("S") for s in orders) == 54


@pytest.fixture(scope="module")
def form():
    if os.environ.get("FD_REPLAY_APPKIT") != "1":
        yield None
        return
    sheet = Sheet()
    try:
        yield sheet
    finally:
        sheet.panel.close()


async def exercise(order, form=None):
    if form:
        form.reset()
        ticket = form.focus()
    slots = Slots()
    assert slots.enqueue(RUN)
    old = slots.active[RUN]
    writes = []
    accepted = False
    previous = None
    current = None
    for step in order:
        if step == "O":
            accepted = old.receive(RUN, 11074)
            assert accepted == (current is None)
            assert not old.receive(RUN, 11074)
            if current:
                assert not current.receive(RUN, 11074)
        elif step == "R":
            release = slots.release_completed if accepted else slots.release_cancelled
            assert not release(RUN, None)
            assert release(RUN, 0)
            assert not release(RUN, 0)
        elif step == "P":
            previous = await asyncio.wait_for(old.resume(RUN, 1), 1)
        elif step == "A":
            if previous and old.dispatch(previous, True):
                writes.append(previous.amount)
        elif step == "S":
            assert slots.enqueue(NEW)
            assert not slots.enqueue(NEW)
            assert not slots.enqueue(RUN)
            current = slots.active[NEW]
        elif step == "N":
            assert current.receive(NEW, 11300)
            assert not current.receive(NEW, 11074)
            assert slots.release_completed(NEW, 0)
        elif step == "W":
            action = await current.resume(NEW, 1)
            assert action.run == NEW
            if form:
                form.apply(current, action, ticket)
            else:
                assert current.dispatch(action, True)
            writes.append(action.amount)
            assert not current.dispatch(action, True)
            assert await current.resume(NEW, 1) is None
    assert not slots.active and set(slots.completed) == {NEW}
    return writes, previous, old


@pytest.mark.parametrize("order", schedules())
async def test_revision_order(order, form):
    writes, previous, old = await exercise(order, form)
    assert (previous is not None) == (order.index("P") < order.index("S"))
    assert writes == [11300] and not old.consumed
    if form:
        assert form.cell.stringValue() == form.cell.currentEditor().string() == "11300"


async def test_freeze_only_control(monkeypatch):
    # Remove only the goal revocation, and count stale permissions without UI.
    monkeypatch.setattr(Gate, "change_goal", lambda self: None)
    leaked = []
    for order in schedules():
        writes, _, _ = await exercise(order)
        if 11074 in writes:
            leaked.append(order)
    assert len(leaked) == 54
    assert all(s.index("O") < s.index("S") for s in leaked)


@pytest.mark.parametrize("replacement", [NEW, replace(RUN, attempt=2)])
async def test_replacement_waits_at_capacity_but_revokes_immediately(replacement):
    slots = Slots()
    for i in range(10):
        assert slots.enqueue(replace(RUN, task=f"D{i}"))
    old = slots.active[RUN]
    assert old.receive(RUN, 11074)
    action = await old.resume(RUN, 1)
    assert slots.enqueue(replacement)
    assert slots.pending == [replacement]
    assert not old.dispatch(action, True)
    assert not slots.release_completed(RUN, None)
    assert slots.release_completed(RUN, 0)
    assert set(slots.completed) == set()
    assert not slots.pending and replacement in slots.active
    assert not old.dispatch(action, True)


@pytest.mark.parametrize("pause", [False, True])
async def test_new_goal_or_lost_focus_never_revives_either_amount(pause):
    slots = Slots()
    slots.enqueue(RUN)
    old = slots.active[RUN]
    assert old.receive(RUN, 11074)
    assert slots.release_completed(RUN, 0)
    original = await old.resume(RUN, 1)
    slots.enqueue(NEW)
    current = slots.active[NEW]
    assert current.receive(NEW, 11300)
    action = await current.resume(NEW, 1)
    if pause:
        current.change_goal()
    assert not current.dispatch(action, pause)
    assert not current.dispatch(action, True)
    assert not old.dispatch(original, True)


async def test_unavailable_replacement_does_not_reinstate_old_result():
    slots = Slots()
    slots.enqueue(RUN)
    old = slots.active[RUN]
    assert old.receive(RUN, 11074)
    proposal = await old.resume(RUN, 1)
    assert slots.release_completed(RUN, 0)
    assert slots.enqueue(NEW)
    assert slots.cancel(NEW)
    assert slots.release_cancelled(NEW, -15)
    assert not old.dispatch(proposal, True)
    assert not slots.enqueue(RUN)
    assert not slots.completed and not slots.active


def test_live_archive():
    data = check(ARCHIVE)
    assert data["cell"] == "11300"


@pytest.mark.parametrize(
    "issue", ["stale", "duplicate", "amount", "overlap", "history", "table"]
)
def test_corrupt_archive(tmp_path, issue):
    root = tmp_path / "case"
    copytree(ARCHIVE, root)
    trace = root / "trace.json"
    data = json.loads(trace.read_text())
    old, new = sorted(data["arrivals"], key=lambda r: r["revision"])
    if issue == "stale":
        old["accepted"] = True
    elif issue == "duplicate":
        data["writes"].append(data["writes"][0])
    elif issue == "amount":
        data["writes"][0]["amount"] = 11074
    elif issue == "overlap":
        new["writer"]["sent_ms"] = old["writer"]["done_ms"]
    elif issue == "history":
        (folder(root, NEW) / "history.md").write_text(
            (folder(root, RUN) / "history.md").read_text()
        )
    elif issue == "table":
        (folder(root, NEW) / "out/comparison.md").write_text(
            (folder(root, RUN) / "out/comparison.md").read_text()
        )
    trace.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        check(root)
