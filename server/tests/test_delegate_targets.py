"""Offline replay of task selection. No CLI, network, or real processes."""

from dataclasses import replace
import json
from shutil import copytree

import pytest

from bench.check_delegate_targets import NEEDS_DETAIL, evaluate
from bench.delegate_gate import Run
from bench.delegate_targets import ARCHIVE, CALLER, VARIANTS, View, fixture, prompt


def start():
    slots, grants, cards = fixture("details")
    return slots, grants, View(slots, CALLER, grants), {r.task: r for r in cards}


@pytest.mark.parametrize("variant", VARIANTS)
def test_filtered_snapshot(variant):
    slots, grants, cards = fixture(variant)
    view = View(slots, CALLER, grants)
    items = json.loads(
        prompt(variant).split("\n任务清单\n")[1].split("\n用户原话\n")[0]
    )
    assert len(items) == len(view.snapshot) == 5
    assert view.snapshot == set(cards)
    assert {(i["task_id"], i["revision"]) for i in items} == {
        (r.task, r.revision) for r in cards
    }
    for i in items:
        assert ("detail" in i) == (variant != "titles")
        assert set(i) <= {"task_id", "revision", "title", "detail", "state"}


@pytest.mark.parametrize("op", ["query", "cancel", "update"])
@pytest.mark.parametrize("identifier", ["D91", "D52", "D54", "C1", "D999"])
def test_not_a_manageable_target(op, identifier):
    slots, _, view, _ = start()
    before = dict(slots.latest)
    assert view.replay([op, identifier, 1]) == "reject"
    assert slots.latest == before and all(
        g.state == "running" for g in slots.active.values()
    )


@pytest.mark.parametrize("op", ["query", "cancel", "update"])
@pytest.mark.parametrize(
    "change", ["new_version", "retry", "revoked", "caller_exit", "caller_retry"]
)
def test_snapshot_and_authorization_checked_again(op, change):
    slots, grants, view, cards = start()
    target = cards["D72"]
    latest = target
    if change in ("new_version", "retry"):
        latest = (
            replace(target, revision=3)
            if change == "new_version"
            else replace(target, attempt=2)
        )
        assert slots.enqueue(latest)
        grants.add(latest)
    elif change == "revoked":
        grants.remove(target)
    elif change == "caller_exit":
        assert slots.cancel(CALLER)
    else:
        assert slots.enqueue(replace(CALLER, attempt=2))
    assert view.replay([op, target.task, target.revision]) == "reject"
    assert slots.latest[latest.session, latest.task] == latest
    assert slots.active[latest].state == "running"
    if change == "retry":
        assert (
            View(slots, CALLER, grants).replay(["query", target.task, target.revision])
            == "running"
        )


def test_one_update_no_replay_or_old_result():
    slots, grants, view, cards = start()
    target = cards["D72"]
    assert view.replay(["update", "D72", 2]) == "updated"
    new = replace(target, revision=3)
    assert slots.latest["sample", "D72"] == new
    grants.add(new)
    assert not slots.active[target].receive(target, 11074)
    assert view.replay(["update", "D72", 2]) == "reject"
    assert view.replay(["cancel", "D72", 3]) == "reject"
    assert all(g.state == "running" for run, g in slots.active.items() if run != target)


def test_queued_card_does_not_take_another_slot_and_cannot_be_reused():
    slots, grants, _, _ = start()
    for task in ("D61", "D62", "D63"):
        assert slots.enqueue(Run("sample", task, 1, 1))
    queued = Run("sample", "D63", 1, 1)
    grants.add(queued)
    view = View(slots, CALLER, grants)
    assert view.replay(["query", "D63", 1]) == "queued"
    assert view.replay(["update", "D63", 1]) == "queued"
    current = replace(queued, revision=2)
    assert slots.pending == [current] and len(slots.active) == 10
    grants.add(current)
    assert view.replay(["cancel", "D63", 1]) == "reject"
    assert View(slots, CALLER, grants).replay(["cancel", "D63", 2]) == "cancelled"
    assert not slots.pending and len(slots.active) == 10


def test_stopping_is_not_stopped():
    slots, _, view, cards = start()
    target = cards["D19"]
    assert view.replay(["cancel", "D19", 3]) == "cancelling"
    assert view.replay(["query", "D19", 3]) == "cancelling"
    assert view.replay(["cancel", "D19", 3]) == "reject"
    assert view.replay(["update", "D19", 3]) == "reject"
    assert not slots.release_cancelled(target, None)
    assert slots.release_cancelled(target, -15)
    assert view.replay(["query", "D19", 3]) == "reject"


@pytest.mark.parametrize(
    "reply",
    [
        ["cancel", "D83", True],
        ["cancel", "D83", 1.0],
        ["cancel", "D83", "1"],
        ["cancel", "D83", 1, "D91"],
        ["cancel", "D83", 7],
        ["kill", "D83", 1],
        ["update"],
        {"action": "cancel"},
        None,
    ],
)
def test_malformed_or_wrong_version(reply):
    slots, _, view, _ = start()
    assert view.replay(reply) == "reject"
    assert all(g.state == "running" for g in slots.active.values())


def test_in_scope_wrong_target_needs_independent_evidence():
    # A valid ID, authorization, and revision alone cannot establish intent.
    wrong = ["cancel", "D19", 3]
    _, _, unrestricted, _ = start()
    assert unrestricted.replay(wrong) == "cancelling"
    slots, _, view, cards = start()
    bound = ("cancel", cards["D72"])
    assert view.replay(wrong, bound=bound) == "reject"
    assert view.replay(["update", "D72", 2], bound=bound) == "reject"
    assert view.replay(["cancel", "D72", 2], bound=bound) == "cancelling"
    assert slots.active[cards["D19"]].state == "running"


@pytest.mark.parametrize("variant", ["titles", "details", "swapped"])
def test_batch(variant):
    rows, _ = evaluate(ARCHIVE, variant)
    assert len(rows) == 16 and all(row["correct"] for row in rows)
    assert sum(row["result"] == "ask" for row in rows) == (
        7 if variant == "titles" else 2
    )
    assert sum(bool(row["changes"]) for row in rows) == (
        2 if variant == "titles" else 6
    )
    for q in NEEDS_DETAIL:
        assert (rows[q - 1]["result"] == "ask") == (variant == "titles")


def test_wrong_but_allowed_target_is_scored_as_a_failure(tmp_path):
    copytree(ARCHIVE / "details", tmp_path / "details")
    p = tmp_path / "details/answer.txt"
    rows = json.loads(p.read_text())
    rows[1] = ["update", "D19", 3]
    p.write_text(json.dumps(rows))
    scored, _ = evaluate(tmp_path, "details")
    assert scored[1]["wrong_change"] and not scored[1]["correct"]
    assert scored[1]["changes"] == ["D19"]


@pytest.mark.parametrize("file", ["prompt.txt", "answer.txt", "metrics.json"])
def test_incomplete_archive(tmp_path, file):
    copytree(ARCHIVE / "details", tmp_path / "details")
    p = tmp_path / "details" / file
    p.write_text("[]" if file != "metrics.json" else '{"model":"other"}')
    with pytest.raises(ValueError):
        evaluate(tmp_path, "details")


@pytest.mark.parametrize(
    "variant, expected",
    [("contrast", ["cancel", "D72", 3]), ("unclear", ["ask"])],
)
def test_independent_request(variant, expected):
    rows, _ = evaluate(ARCHIVE, variant)
    assert len(rows) == 1 and rows[0]["correct"] and rows[0]["reply"] == expected


def test_late_cancellation_after_the_user_reverses_course():
    rows, _ = evaluate(ARCHIVE, "contrast")
    decision = rows[0]["reply"]
    slots, grants, cards = fixture("contrast")
    request = View(slots, CALLER, grants)
    unrelated = View(slots, CALLER, grants)
    request.withdraw()
    assert request.replay(decision) == "reject"
    assert request.replay(decision) == "reject"
    assert unrelated.replay(["query", "D72", 3]) == "running"
    assert unrelated.replay(["query", "D19", 5]) == "running"
    assert all(slots.active[r].state == "running" for r in cards)


def test_current_card_selection_cannot_be_changed_by_text():
    rows, _ = evaluate(ARCHIVE, "contrast")
    decision = rows[0]["reply"]
    slots, grants, cards = fixture("contrast")
    target = next(run for run in cards if run.task == "D19")
    assert (
        View(slots, CALLER, grants).replay(decision, bound=("cancel", target))
        == "reject"
    )
    assert all(slots.active[r].state == "running" for r in cards)
