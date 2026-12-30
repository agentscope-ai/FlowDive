"""Synthetic handoff, cancellation and stale event checks. No model or GUI."""

import asyncio
import csv
from dataclasses import replace
from itertools import product
from pathlib import Path
from statistics import median

import pytest

from bench.delegate_gate import Gate, Slots
from bench.delegate_replay import RUN, process, snapshot, verify


@pytest.mark.parametrize(
    ("filename", "fast", "slow", "wins"),
    [
        ("mac-delegate.csv", 27.8, 103.3, 12),
        ("mac-delegate-repeat.csv", 29.0, 99.6, 11),
    ],
)
def test_paired_sheet_runs(filename, fast, slow, wins):
    path = Path(__file__).resolve().parents[1] / "docs" / filename
    with path.open() as stream:
        rows = list(csv.DictReader(stream))
    cases = set(product(range(6), ("serial", "overlap"), (0, 250)))
    by_case = {}
    for row in rows:
        rep, mode, delay = int(row["rep"]), row["mode"], int(row["delay_ms"])
        case = rep, mode, delay
        cases.remove(case)
        assert int(row["amount"]) == 11074 + rep
        ack, result, prepared, resumed, verified = (
            float(row[key + "_ms"])
            for key in ("registered", "result", "prepared", "resumed", "verified")
        )
        assert (
            ack <= min(result, prepared) <= max(result, prepared) <= resumed <= verified
        )
        assert int(row["early"]) == int(result <= prepared)
        if mode == "serial":
            assert int(row["early"]) == 1
        by_case[case] = verified
    assert not cases
    faster = 0
    for delay, expected in ((0, fast), (250, slow)):
        savings = [
            by_case[i, "serial", delay] - by_case[i, "overlap", delay] for i in range(6)
        ]
        assert round(median(savings), 1) == expected
        faster += sum(saving > 0 for saving in savings)
    assert faster == wins


@pytest.mark.parametrize("early", [False, True])
async def test_result_delivered_to_only_one_waiter(early):
    gate = Gate(RUN)
    if early:
        assert gate.receive(RUN, 11074)
    async with asyncio.timeout(1):
        waits = [asyncio.create_task(gate.resume(RUN, 1)) for _ in range(2)]
        await asyncio.sleep(0)
        if not early:
            assert not any(w.done() for w in waits)
            assert gate.receive(RUN, 11074)
        assert not gate.receive(RUN, 9999)
        actions = [action for action in await asyncio.gather(*waits) if action]
    assert len(actions) == 1 and actions[0].amount == 11074
    assert gate.dispatch(actions[0], True)
    assert not gate.dispatch(actions[0], True)


@pytest.mark.parametrize(
    "foreign",
    [
        replace(RUN, session="other"),
        replace(RUN, task="D8"),
        replace(RUN, revision=2),
        replace(RUN, attempt=2),
    ],
)
async def test_other_or_expired_run_cannot_wake_or_cancel(foreign):
    gate = Gate(foreign)
    assert not gate.receive(RUN, 9999) and not gate.freeze(RUN)
    assert not gate.ready.is_set()
    assert await gate.resume(RUN, 1) is None
    assert gate.receive(foreign, 11074)
    assert (await gate.resume(foreign, 1)).amount == 11074


@pytest.mark.parametrize("when", ["waiting", "ready", "proposed", "focus"])
async def test_goal_switch_preserves_card_but_never_writes(when):
    gate = Gate(RUN)
    waiter = asyncio.create_task(gate.resume(RUN, 1))
    await asyncio.sleep(0)
    if when == "waiting":
        gate.change_goal()
    assert gate.receive(RUN, 11074)
    if when == "ready":
        gate.change_goal()
    action = await asyncio.wait_for(waiter, 1)
    if when in ("waiting", "ready"):
        assert action is None
    else:
        assert action is not None
        if when == "proposed":
            gate.change_goal()
        assert not gate.dispatch(action, when != "focus")
        assert not gate.dispatch(action, True)
    assert gate.amount == 11074 and gate.state == "completed"


async def test_stop_only_own_worker_and_hold_until_exit(tmp_path):
    gate = Gate(RUN)
    a = snapshot(tmp_path, RUN, 0)
    b = snapshot(tmp_path, replace(RUN, task="D8"), 1)
    async with process(a, 3000) as target, process(b, 10) as other:
        waiter = asyncio.create_task(gate.resume(RUN, 1))
        await asyncio.sleep(0)
        assert gate.freeze(RUN)
        assert not gate.receive(RUN, 11074)
        assert not gate.confirm_exit(RUN, target.returncode)
        assert not gate.freeze(RUN) and gate.state == "cancelling"
        assert await asyncio.wait_for(waiter, 1) is None
        target.terminate()
        assert await target.wait() != 0
        assert gate.confirm_exit(RUN, target.returncode)
        assert not gate.receive(RUN, 11074) and gate.state == "cancelled"
        assert not (a / "out/result.md").exists()
        assert await other.wait() == 0 and verify(b, 1) == 11075


async def test_retry_and_lost_receipt_use_separate_output(tmp_path):
    retry = replace(RUN, attempt=2)
    old = snapshot(tmp_path, RUN, 0)
    current = snapshot(tmp_path, retry, 0)
    assert (old / "history.md").read_bytes() == (current / "history.md").read_bytes()
    assert (old / "materials/quotes.csv").read_bytes() == (
        current / "materials/quotes.csv"
    ).read_bytes()
    gate = Gate(retry)
    async with process(current, 0) as child:
        assert await child.wait() == 0
    # Deliver a stale output after the successful attempt and recover its receipt.
    (old / "out/result.md").write_text("incomplete")
    assert not gate.receive(RUN, 9999)
    assert gate.receive(retry, verify(current, 0))
    assert not gate.receive(retry, verify(current, 0))
    assert (await gate.resume(retry, 1)).amount == 11074
    (current / "out/comparison.md").write_text("incomplete")
    with pytest.raises(ValueError, match="Incorrect quote"):
        verify(current, 0)


def test_priority_after_confirmed_exit_at_capacity():
    slots = Slots()
    compression = replace(RUN, task="C1")
    assert slots.reserve_compaction(compression)
    assert not slots.reserve_compaction(compression)
    assert not slots.reserve_compaction(replace(compression, session="other"))
    tasks = [
        replace(RUN, task=f"D{i}", session="other" if i == 1 else "sample")
        for i in range(1, 14)
    ]
    for task in tasks:
        assert slots.enqueue(task)
        assert not slots.enqueue(task)
    assert len(slots.active) == 10 and slots.pending == tasks[10:]
    assert slots.cancel(tasks[12]) and slots.pending == tasks[10:12]
    slots.prioritize(tasks[11])
    # A direct card cancellation needs no extra worker, even at capacity.
    assert slots.cancel(RUN)
    assert not slots.active[RUN].receive(RUN, 11074)
    assert not slots.release_cancelled(RUN, None)
    assert len(slots.active) == 10 and slots.pending == [tasks[11], tasks[10]]
    assert slots.release_cancelled(RUN, -15)
    assert not slots.release_cancelled(RUN, -15)
    assert len(slots.active) == 10 and tasks[11] in slots.active
    assert slots.pending == [tasks[10]] and slots.compaction == compression


def test_manage_only_sees_authorized_peers():
    slots = Slots()
    own_new = replace(RUN, revision=2)
    foreign = replace(RUN, session="foreign", task="D9")
    peer = replace(RUN, task="D8")
    hidden = replace(RUN, task="D10")
    compression = replace(RUN, task="C1")
    assert slots.reserve_compaction(compression)
    grants = {RUN, own_new, foreign, peer, compression}
    for task in (RUN, own_new, foreign, peer, hidden):
        slots.enqueue(task)
    assert slots.visible(RUN, grants) == set()
    assert not slots.manage_cancel(RUN, grants, peer)
    assert slots.visible(own_new, grants) == {peer}
    assert slots.visible(compression, grants) == set()
    for unavailable in (
        RUN,
        own_new,
        foreign,
        compression,
        hidden,
        replace(peer, revision=2),
    ):
        assert not slots.manage_cancel(own_new, grants, unavailable)
    assert slots.manage_cancel(own_new, grants, peer)
    assert slots.active[peer].state == "cancelling"
    assert slots.visible(peer, grants) == set()
    assert slots.active[own_new].state == "running"
    assert not slots.active[RUN].receive(RUN, 11074)
