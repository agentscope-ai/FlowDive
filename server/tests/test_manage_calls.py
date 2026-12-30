"""Offline replay of the synthetic manage probe. No credentials or CLI required."""

from dataclasses import replace
import json

import pytest

from bench.manage_calls import CASES, ROOT, cli, result, stop_at_receipt
from bench.manage_fixture import Controller


@pytest.mark.parametrize("mode", ["baseline", "receipt"])
@pytest.mark.parametrize("case", CASES)
def test_replay(mode, case, tmp_path):
    path = ROOT / "docs" / "manage-calls" / mode / (case + ".json")
    trace = json.loads(path.read_text())
    assert trace["model"] == cli.MODEL
    assert (trace["hint"], trace["user"]) == CASES[case]
    assert trace.get("receipt_only", False) == (mode == "receipt")
    records = trace["responses"]
    controller = Controller(tmp_path / "withdrawn")
    assert records[0]["args"] == {"action": "list"}
    assert len(records) == (3 if mode == "baseline" and case != "ambiguous" else 2)
    for i, row in enumerate(records):
        assert row["effort"] == "xhigh"
        assert row["sent_ms"] < row["done_ms"]
        if i:
            assert row["sent_ms"] >= records[i - 1]["receipt_ms"]
        if case == "withdrawn" and i == 1:
            assert row["sent_ms"] < trace["withdraw_ms"] < row["done_ms"]
            controller.withdrawn.touch()
        if "args" in row:
            assert row["receipt_ms"] >= row["done_ms"]
            assert controller.manage(**row["args"]) == row["receipt"]
        if mode == "receipt" and stop_at_receipt(row):
            assert i == len(records) - 1
    states = {r.task: g.state for r, g in controller.slots.active.items()}
    assert {k: v for k, v in states.items() if v != "running"} == (
        {"D83": "cancelling"} if case == "specific" else {}
    )
    if case == "specific":
        assert records[1]["receipt"] == {
            "status": "cancelling",
            "task_id": "D83",
            "revision": 1,
        }
    elif case == "ambiguous":
        question = records[-1]["text"]
        assert "客户交流会" in question and "内部例会" in question
        if mode == "receipt":
            assert (
                len(question) <= 60 and question.endswith("？") and "\n" not in question
            )
    else:
        assert records[1]["args"] == {
            "action": "cancel",
            "task_id": "D19",
            "revision": 3,
        }
        assert all(row["receipt"] == {"status": "withdrawn"} for row in records[1:])


def test_one_request_only_and_current_snapshot(tmp_path):
    c = Controller(tmp_path / "withdrawn")
    assert c.manage("cancel", "D83", 1)["status"] == "reject"
    tasks = c.manage("list")["tasks"]
    assert {t["task_id"] for t in tasks} == {"D83", "D46", "D72", "D19", "D35"}
    for task_id, revision in [
        ("D91", 1),
        ("D83", True),
        ("D83", 2),
        ("C1", 1),
        ("D52", 1),
        ("D54", 1),
    ]:
        assert c.manage("cancel", task_id, revision)["status"] == "reject"
    old = next(r for r in c.cards if r.task == "D83")
    assert c.slots.enqueue(replace(old, attempt=2))
    assert c.manage("cancel", "D83", 1)["status"] == "reject"
    assert c.manage("cancel", "D46", 4)["status"] == "cancelling"
    assert c.manage("cancel", "D35", 1)["status"] == "reject"


def test_reject_unexpected_calls():
    item = dict(
        type="function_call", name="manage", call_id="a", arguments='{"action":"list"}'
    )
    response = dict(model=cli.MODEL, status="completed", output=[item])
    assert result(response) == item
    for output in (
        [],
        [item, item],
        [dict(item, name="shell")],
        [dict(item, arguments='{"action":"list","caller":"D7"}')],
    ):
        with pytest.raises(ValueError):
            result(dict(response, output=output))
