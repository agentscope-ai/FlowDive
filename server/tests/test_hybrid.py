"""No provider or task access. Check selection, simulated races and raw evidence."""

from collections import Counter
from dataclasses import replace
import json

import pytest

from bench.check_hybrid import ARCHIVE, KEY, load, score, verify
from bench.delegate_targets import REQUESTS, SINGLES
from bench.hybrid import trial
from bench.hybrid_cases import CASES, scene
from bench.target_latency import EXTRA, HOLDOUT


def fake(answer):
    return {"stop": "stop"}, json.dumps(answer)


A = ["cancel", "D85", 2]
B = ["cancel", "D38", 4]


def test_fresh_requests():
    assert len(CASES) == len(set(CASES)) == 32
    assert not set(CASES).intersection((*REQUESTS, *SINGLES.values(), *EXTRA, *HOLDOUT))
    assert Counter(k[0] for k in KEY) == dict(
        cancel=8, ask=8, none=6, query=5, update=3, list=1, missing=1
    )
    for key in KEY:
        assert scene()[0].replay(key) != "reject"


@pytest.mark.parametrize(
    "first,second,expected,route",
    [
        (A, A, "cancelling", "verify"),
        (A, B, "clarify", "verify"),
        (A, ["ask"], "clarify", "verify"),
        (A, ["cancel", "D85", 1], "clarify", "verify"),
        ([A], A, "clarify", "fallback"),
        ([A], [A], "rejected", "fallback"),
        (["query", "D24", True], ["query", "D24", 3], "running", "fallback"),
        (["query", "D24", 3], None, "running", "direct"),
        (["ask"], None, "ask", "direct"),
        (["none"], None, "none", "direct"),
        (["update", "D24", 3], None, "updated", "direct"),
    ],
)
def test_dispatch(first, second, expected, route):
    calls = []

    def front(text):
        calls.append(text)
        return fake(first)

    def back(text):
        calls.append(text)
        return fake(second)

    view, cards = scene()
    row = trial("synthetic", front, back, setup=lambda: (view, cards))
    assert row["result"] == expected and row["route"] == route
    assert calls == [row["prompt"]] * (1 if route == "direct" else 2)
    affected = {r.task for r, g in view.slots.active.items() if g.state != "running"}
    assert affected == {"updated": {"D24"}, "cancelling": {"D85"}}.get(expected, set())


@pytest.mark.parametrize(
    "change", ["withdraw", "revoke", "retry", "revise", "caller_stopped"]
)
def test_user_or_card_changes_while_both_models_agree(change):
    view, cards = scene()
    slots = view.slots
    target = next(r for r in view.snapshot if r.task == "D85")

    def second(_):
        if change == "withdraw":
            view.withdraw()
        elif change == "revoke":
            view.grants.remove(target)
        elif change == "caller_stopped":
            assert slots.cancel(view.caller)
        else:
            new = (
                replace(target, attempt=2)
                if change == "retry"
                else replace(target, revision=3)
            )
            assert slots.enqueue(new)
            view.grants.add(new)
        return fake(A)

    result = trial("synthetic", lambda _: fake(A), second, setup=lambda: (view, cards))
    assert result["result"] == "withdrawn"
    latest = slots.latest[target.session, target.task]
    assert slots.active[latest].state == "running"


def test_withdrawal_before_fallback():
    view, cards = scene()

    def first(_):
        view.withdraw()
        return fake(A)

    with pytest.raises(ValueError, match="withdrawn"):
        trial(
            "synthetic",
            first,
            lambda _: pytest.fail("must not request second judgment"),
            setup=lambda: (view, cards),
        )


def test_agreement_cannot_prove_intent():
    row = trial("取消周一的财务例会纪要", lambda _: fake(A), lambda _: fake(A))
    assert row["result"] == "cancelling" and row["protected"] != B


@pytest.mark.parametrize(
    "damage",
    ["text", "input", "identity", "routing", "late", "result", "primary", "guarded"],
)
def test_corrupt_archive(damage):
    row = next(row for row in load() if row["route"] == "verify")
    original = row["text"]
    if damage == "text":
        row["text"] = "another"
    elif damage == "input":
        row["prompt"] += "another"
    elif damage == "identity":
        row["back"]["metrics"]["echoed_effort"] = "medium"
    elif damage == "routing":
        row["back"] = None
    elif damage == "late":
        row["checked_ms"] = row["plain_ms"]
    elif damage == "result":
        row["result"] = "invalid"
    elif damage == "primary":
        row["plain"] = ["unknown"]
    else:
        row["protected"] = ["unknown"]
    with pytest.raises(ValueError):
        verify(row, original)


def test_missing_row(tmp_path):
    archive = tmp_path / "rows"
    archive.write_text("\n".join(ARCHIVE.read_text().splitlines()[1:]))
    with pytest.raises(ValueError):
        load(archive)


def test_archive_replays_independently():
    rows = load()
    assert len(rows) == 32
    for policy in ("primary", "plain", "protected"):
        stats, errors = score(rows, policy)
        assert stats.get("correct", 0) + len(errors) == len(rows)


def test_decisions_in_fresh_samples():
    rows = load()
    assert Counter(r["route"] for r in rows) == {
        "verify": 6,
        "fallback": 7,
        "direct": 19,
    }
    for name, correct, permitted in (
        ("primary", 24, 6),
        ("plain", 30, 7),
        ("protected", 29, 6),
    ):
        stats, _ = score(rows, name)
        assert (
            stats["correct"] == correct and stats["intended_cancellations"] == permitted
        )
        assert not stats.get("wrong_cancel") and not stats.get("wrong_update")
    assert rows[5]["result"] == "clarify" and rows[8]["result"] == "rejected"


def test_known_cases_separate_from_fresh():
    from bench.check_hybrid import recheck

    known = recheck(ARCHIVE.with_name("hybrid-recheck.jsonl"))
    assert len(known) == 5
    assert all(r["same_as_previous"] and r["status"] == "clarify" for r in known)
    assert all(json.loads(r["back"]["answer"]) == ["ask"] for r in known)


@pytest.mark.parametrize("corrupt", ["case", "reply", "result"])
def test_recheck_tampering(tmp_path, corrupt):
    from bench.check_hybrid import recheck

    rows = [
        json.loads(line)
        for line in ARCHIVE.with_name("hybrid-recheck.jsonl").read_text().splitlines()
    ]
    if corrupt == "case":
        rows[0]["case"] = "details4"
    elif corrupt == "reply":
        rows[1]["back"]["answer"] = json.dumps(rows[1]["primary"])
    else:
        rows[2]["status"] = "cancelling"
    path = tmp_path / "altered"
    path.write_text("\n".join(map(json.dumps, rows)))
    with pytest.raises(ValueError):
        recheck(path)
