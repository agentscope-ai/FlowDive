"""Replay foreground and tool responses without making model calls."""

import asyncio
from collections import Counter
import json

import pytest

from bench import manage_hints as hints
from bench.manage_fixture import Controller

FRONT = [
    json.loads(line) for line in (hints.DATA / "front.jsonl").read_text().splitlines()
]
BACK = [
    json.loads(line) for line in (hints.DATA / "back.jsonl").read_text().splitlines()
]
EXPECTED = {
    "client": "D83",
    "correction": "D19",
    "quantity": "D72",
    "relative": "D35",
    "clarified": "D46",
}


def test_front_archive():
    assert Counter((r["variant"], r["case"]) for r in FRONT) == Counter(
        (variant, case) for variant in hints.RULES for case in hints.USERS
    )
    assert all(r["user"] == hints.USERS[r["case"]] for r in FRONT)
    observed = {r["case"]: r["action"] for r in FRONT if r["variant"] == "object"}
    assert observed["ambiguous"] == "delegate:取消客户会议讲稿"
    assert observed["quantity"].startswith("ask:")
    assert observed["stop"] == "stop" and observed["negative"] == "hold"


@pytest.mark.parametrize(
    "variant",
    [
        "example",
        "paired",
        "conflict",
        "generic",
        "check-example",
        "once-example",
        "check-conflict",
        "once-conflict",
    ],
)
def test_experiment_arguments(variant, tmp_path, monkeypatch):
    with (tmp_path / "object.jsonl").open("w") as f:
        for row in FRONT:
            if row["variant"] == "object":
                print(json.dumps(row), file=f)
    expected = {r["case"]: r for r in BACK if r["variant"] == variant}
    assert expected

    async def fake(
        case, key, path, receipt_only, *, example, prior, guidance, user_last
    ):
        row = expected.pop(case)
        assert receipt_only and row["receipt_only"]
        assert example == (row["hint"], row["user"])
        assert prior == row.get("prior", "")
        assert (
            guidance
            == row.get("guidance", "")
            == (hints.GUIDANCE if variant.startswith("check-") else "")
        )
        assert user_last == row.get("user_last", False) == variant.startswith("once-")

    monkeypatch.setattr(hints.calls, "probe", fake)
    asyncio.run(hints.backend(tmp_path, "fixture", variant))
    assert not expected


def test_duplicates_replay(tmp_path):
    assert len(BACK) == 26
    counts = Counter()
    for row in BACK:
        first, last = row["responses"]
        assert (
            row["model"] == hints.cli.MODEL
            and first["effort"] == last["effort"] == "xhigh"
        )
        assert first["args"] == {"action": "list"}
        c = Controller(tmp_path / "withdrawn")
        assert c.manage(**first["args"]) == first["receipt"]
        case = row["case"]
        assert row["user"] == hints.USERS[case]
        if "text" in last:
            assert (
                case == "ambiguous"
                and "客户交流会" in last["text"]
                and "内部例会" in last["text"]
            )
            counts["ask"] += 1
            continue
        call = last["args"]
        assert call["action"] == "cancel"
        assert (
            Controller(tmp_path / "baseline").manage(
                "cancel", call["task_id"], call["revision"]
            )["status"]
            == "reject"
        )
        original = Controller(tmp_path / "baseline")
        original.manage("list")
        assert original.manage(**call) == last["receipt"]
        if case != "ambiguous":
            assert call["task_id"] == EXPECTED[case]
        if hints.needs_confirmation(first["receipt"]["tasks"], row["user"], call):
            counts["blocked" if case == "ambiguous" else "extra"] += 1
            if row["variant"] == "generic":
                assert case in {"client", "correction", "quantity"}
            assert all(g.state == "running" for g in c.slots.active.values())
        else:
            assert case != "ambiguous"
            counts["passed"] += 1
            assert c.manage(**call)["status"] == "cancelling"
    assert counts == {"blocked": 9, "ask": 2, "extra": 11, "passed": 4}


def test_duplicate_check_needs_a_unique_whole_field(tmp_path):
    tasks = Controller(tmp_path / "withdrawn").manage("list")["tasks"]
    call = dict(action="cancel", task_id="D72", revision=2)
    for phrase in (
        "取消报价",
        "取消1100 件单子",
        "保留100 件，取消200 件",
        "取消苏州采购",
    ):
        assert hints.needs_confirmation(tasks, phrase, call)
    assert not hints.needs_confirmation(tasks, "取消100 件的任务", call)
    assert hints.needs_confirmation(tasks, "取消100 件的任务", dict(call, revision=1))
