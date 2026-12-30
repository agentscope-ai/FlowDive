"""Offline checks for the synthetic foreground/background handoff."""

import json
import shutil

import pytest

from bench.check_delegate_loop import ARCHIVE, report, validate_case
from bench.delegate_loop import hint, check_type
from bench.pipeline import current


def test_complete_and_tracked():
    report(ARCHIVE)


def test_result_is_one_separate_block_before_current_screen_and_hint():
    result = current("fixture", None, "B4 is focused", before_image="Verified quote")
    blocks = result["content"]
    assert [b["type"] for b in blocks] == ["text", "image_url", "text"]
    assert blocks[0]["text"] == "Verified quote" and blocks[1]["uuid"] == "fixture"
    assert blocks[2]["text"] == "B4 is focused"
    assert len(current("fixture", None, "ready")["content"]) == 2


@pytest.mark.parametrize(
    "line",
    [
        "delegate:",
        "delegate:材料\ndone",
        "delegate:读取/临时表",
        "delegate:这里有超过八个汉字",
        "wait:D7",
    ],
)
def test_invalid_hint(line):
    with pytest.raises(ValueError):
        hint(dict(stop="stop", answer=line))


@pytest.mark.parametrize(
    "line", ['type:"11074"\ndone', "type:11074", 'type:"11300"', 'type:"11,074"']
)
def test_bad_amount(line):
    with pytest.raises(ValueError):
        check_type(dict(stop="stop", answer=line), 11074)


@pytest.mark.parametrize(
    "bad",
    [
        "wait",
        "stale",
        "repeated",
        "premature",
        "type",
        "receipt",
        "pause",
        "expose",
        "focus",
    ],
)
def test_untrusted_replays(tmp_path, bad):
    case = "pause" if bad in ("pause", "expose") else "fill"
    shutil.copytree(ARCHIVE / case, tmp_path / case)
    path = tmp_path / case / "trace.json"
    t = json.loads(path.read_text())
    trace = t["trace"]
    if bad == "wait":
        trace[2]["reply"]["answer"] = "wait:D0"
    elif bad == "stale":
        trace[3]["block"] = trace[3]["block"].replace("第1版", "第2版")
    elif bad == "repeated":
        trace[4]["block"] = trace[3]["block"]
    elif bad == "premature":
        t["resume_ms"] = t["wait_ms"]
    elif bad == "type":
        trace[3]["reply"]["answer"] = 'type:"11300"'
    elif bad == "receipt":
        t["ref"] = "WRONG"
    elif bad == "pause":
        t["cell"] = "11074"
    elif bad == "expose":
        trace[3]["block"] = "old output"
    else:
        t["ready_ms"] = t["finished_ms"]
    path.write_text(json.dumps(t))
    with pytest.raises(ValueError):
        validate_case(tmp_path, case)
