"""Offline checks for scoped file tools, quote receipts and atomic memory switches."""

from pathlib import Path
import json

import pytest

from bench.handoff_files import invoke
from bench.memory_replay import assess, SILENT, REVISION
from bench.memory_replay import History, OPEN, PAUSE, CONFIRM, REF, QUOTE, fixture


def test_file_contract(tmp_path):
    text = (
        Path(__file__).resolve().parents[1] / "docs/qwen-delivered-xhigh.md"
    ).read_text()
    (tmp_path / "history.md").write_text("test")
    assert invoke(tmp_path, "compact", "read_history", {}) == "test"
    for name, args in [
        ("read_history", {"path": "history.md"}),
        ("read_quotes", {}),
        ("publish_brief", {"markdown": text}),
        ("manage", {}),
        ("publish_summary", {"path": "result.md", "markdown": "test"}),
        ("publish_summary", {"markdown": "   "}),
    ]:
        with pytest.raises(ValueError):
            invoke(tmp_path, "compact", name, args)
    assert not (tmp_path / "out").exists()
    with pytest.raises(ValueError):
        invoke(tmp_path, "quote", "publish_brief", {"markdown": "missing table"})
    assert not (tmp_path / "out").exists()
    invoke(tmp_path, "quote", "publish_brief", {"markdown": text})
    assert (tmp_path / "out/comparison.md").read_text().startswith("## 报价对比")
    with pytest.raises(ValueError):
        invoke(tmp_path, "quote", "publish_brief", {"markdown": text})


def test_reject_link_outside_snapshot(tmp_path):
    root = tmp_path / "fixture"
    root.mkdir()
    f = tmp_path / "other"
    f.write_text("other")
    (root / "history.md").symlink_to(f)
    with pytest.raises(ValueError):
        invoke(root, "quote", "read_history", {})


def test_summary_can_only_be_published_once(tmp_path):
    invoke(tmp_path, "compact", "publish_summary", {"markdown": "accepted"})
    with pytest.raises(ValueError):
        invoke(tmp_path, "compact", "publish_summary", {"markdown": "duplicate"})
    assert (tmp_path / "out/summary.md").read_text() == "accepted\n"


def test_frozen_prefix_live_tail():
    prefix, delivery = fixture()
    receipt = json.loads((QUOTE / "receipt.json").read_text())
    assert receipt["model"] == "qwen3.8-max" and receipt["ref"] == REF
    assert (
        receipt["read_ms"]
        < receipt["sent_ms"]
        < receipt["done_ms"]
        < receipt["published_ms"]
    )
    assert REF in prefix and REF in delivery and "11300" in delivery
    history = History(prefix, pending=True)
    history.append(64, OPEN)
    history.append(65, PAUSE)
    assert history.append(66, delivery)
    assert not history.append(66, delivery)
    with pytest.raises(ValueError):
        history.append(66, "T0066 conflicting event")
    assert not history.append(62, "T0062 too late")
    assert not History("replacement", covered=68).append(66, delivery)
    original = history.render()
    assert not history.preview_swap(0, "too soon")
    assert original == history.render()
    history.append(67, CONFIRM)
    history.pending = False
    assert history.preview_swap(0, "new memory")
    assert not history.preview_swap(0, "stale memory")
    assert history.render() == "\n\n".join(
        ["new memory", OPEN, PAUSE, delivery, CONFIRM]
    )


def test_both_compressions_keep_new_events_exactly_once():
    root = QUOTE.parent
    prefix, delivery = fixture()
    assert (root / "first/history.md").read_text() == prefix
    first = (root / "first/out/summary.md").read_text().strip()
    second = (root / "second/out/summary.md").read_text().strip()
    assert (root / "second/history.md").read_text() == "\n\n".join(
        [first, OPEN, PAUSE, delivery, CONFIRM, REVISION]
    )
    assert (root / "preview.md").read_text().strip() == second + "\n\n" + SILENT
    for stage in ("first", "second"):
        data = json.loads((root / stage / "receipt.json").read_text())
        assert data["sent_ms"] < data["arrival_ms"] < data["first_ms"] < data["done_ms"]


def test_fixture_review_rejects_growth_or_mixed_action_states():
    root = QUOTE.parent
    counts = json.loads((root / "token-counts.json").read_text())
    for stage, issue in (("first", "no_saving"), ("second", "ambiguous_action")):
        text = (root / stage / "out/summary.md").read_text().strip()
        source = counts[stage + "_source"]
        candidate = counts[stage + "_candidate"]
        assert source["compat_equal"] and candidate["compat_equal"]
        assert candidate["chars"] == len(text)
        cutoff = "T0063" if stage == "first" else "T0068"
        assert issue in assess(text, cutoff, source["tokens"], candidate["tokens"])


def test_recovered_terms_and_final_turn():
    from bench.memory_replay import review, preserve_terms

    reasons, memory = review(QUOTE.parent)
    assert reasons == {
        "first": ["no_saving"],
        "second": ["ambiguous_action"],
        "retained": ["missing_terms"],
        "with_terms": [],
    }
    assert memory == (QUOTE.parent / "resumed.md").read_text().strip()
    assert memory.endswith(SILENT) and memory.count(SILENT) == 1
    assert "100 件" in memory and "含税总价加整单运费" in memory
    assert "暂停" in memory and "禁止外发" in memory
    with pytest.raises(ValueError):
        preserve_terms("T0051 价格缺失", memory)
