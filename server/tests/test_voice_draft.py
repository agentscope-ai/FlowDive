"""Candidate integrity, screen revision, and interruption checks without an API."""

import pytest

from bench.check_voice_draft import ARCHIVE, read, validate
from bench.voice_draft import eligible, normalize


def test_partial_never_supplies_authority():
    assert not eligible("秦。")
    assert not eligible("请点击。")
    assert eligible("请点击蓝色按钮。")
    assert normalize(" 请点击蓝色按钮。") == normalize("请点击蓝色按钮")
    assert normalize("请点击蓝色按钮。") != normalize(
        "请点击蓝色按钮，不对，改点绿色的。"
    )
    assert normalize("请点击蓝色按钮。") != normalize("请点击蓝色按钮？")


def test_paired_coverage():
    rows = read(ARCHIVE)
    validate(rows)
    for invalid in (rows[:-1], rows + [rows[0]], [rows[1], *rows[1:]]):
        with pytest.raises(ValueError):
            validate(invalid)


@pytest.mark.parametrize(
    "change",
    [
        "before_final",
        "changed_text",
        "changed_picture",
        "bypass_guard",
        "duplicate",
        "early_landing",
        "false_receipt",
        "new_speech",
    ],
)
def test_reject_broken_action(change):
    rows = read(ARCHIVE)

    def first(scene="single", mode="draft", gap=0):
        return next(
            r["turns"][0]
            for r in rows
            if (r["scene"], r["mode"], r["gap"]) == (scene, mode, gap)
        )

    if change == "before_final":
        t = first()
        t["receipt_ms"] = t["final_ms"] - 1
    elif change == "changed_text":
        t = first("correction", gap=200)
        del t["direct"]
        t["use"] = True
    elif change == "changed_picture":
        first("swap")["direct"]["inline"] = False
    elif change == "bypass_guard":
        t = first(mode="guard")
        t["check_ms"] = t["final_ms"] + 50
    elif change == "duplicate":
        first()["duplicate"] = "sent"
    elif change == "early_landing":
        first()["candidate"]["done_ms"] = first()["verified_ms"] + 1
    elif change == "false_receipt":
        first()["pixel"] = 255
    else:
        t = first("correction", gap=500)
        t["receipt_ms"] = t["final_ms"] + 0.5
    with pytest.raises(ValueError):
        validate(rows)
