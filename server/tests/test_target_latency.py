"""Offline selection accuracy, rejection and streaming tests."""

from copy import deepcopy
import json

import httpx
import pytest

from bench.check_target_latency import (
    DATA,
    SERIES,
    assess,
    key,
    load,
    short_rows,
    fallback,
)
from bench.target_latency import H20, PAIRS, single_text, vllm


@pytest.mark.parametrize("mode,provider", SERIES)
def test_archives(mode, provider):
    rows = load(DATA, mode, provider)
    assert len(rows) == len(SERIES[mode, provider])
    assert all(s["correct"] <= s["count"] for _, s in rows)


def test_paired_prompts():
    left = load(DATA, "single", "none")
    right = load(DATA, "single", "h20")[: len(PAIRS)]
    assert len(left) == len(right) == 10
    for (a, _), (b, _) in zip(left, right, strict=True):
        assert a["case"] == b["case"] and a["text"] == b["text"] == single_text(
            a["case"]
        )
        assert isinstance(json.loads(a["text"].split("\n用户原话\n")[1]), str)
    assert key("swapped2") == ["update", "D19", 5]
    assert key("details2") == ["update", "D72", 2]
    assert key("contrast") == ["cancel", "D72", 3]


@pytest.mark.parametrize(
    "answer",
    [
        '[["cancel","D72",3]]',
        '["cancel","D72",3]\n["cancel","D19",5]',
        '["cancel","D72",3.0]',
        '["cancel","D72",2]',
        '["cancel","D91",1]',
        '["cancel","D72",3,"more"]',
        '["cancel","D72",3',
        '["cancel","D72",3] extra',
    ],
)
def test_strictly_one_current_action(answer):
    row = load(DATA, "single", "none")[0][0]
    result = assess(dict(row, answer=answer))
    assert result["invalid"] and not result["correct"] and not result["wrong_change"]


def test_wrong_but_accessible_cancel():
    row = load(DATA, "single", "none")[0][0]
    result = assess(dict(row, answer='["cancel","D19",5]'))
    assert (
        not result["invalid"] and result["wrong_change"] == 1 and result["correct"] == 0
    )


def test_ambiguous_does_not_authorize_cancellation():
    row = load(DATA, "single", "none")[1][0]
    assert row["case"] == "unclear"
    assert assess(dict(row, answer='["cancel","D83",1]'))["wrong_change"] == 1
    assert assess(dict(row, answer='["ask"]'))["correct"] == 1


def test_legacy_cardinality():
    low = load(DATA, "legacy", "low")
    assert [s["invalid"] for _, s in low] == ["count", "count", "json"]
    assert load(DATA, "legacy", "none")[1][1]["invalid"] == "count"
    assert [s["correct"] for _, s in load(DATA, "legacy", "xhigh")] == [1, 1, 16]


@pytest.mark.parametrize(
    "field,value",
    [
        ("model", "other"),
        ("done_ms", 0),
        ("reasoning_tokens", 10),
        ("echoed_effort", "low"),
    ],
)
def test_wrong_mode_or_timing(field, value):
    row = deepcopy(load(DATA, "single", "none")[0][0])
    row["metrics"][field] = value
    with pytest.raises(ValueError):
        assess(row)


@pytest.mark.parametrize(
    "issue", ["reasoning", "missing_end", "no_usage", "wrong_model", "ok"]
)
def test_vllm_stream(issue):
    def handle(req):
        body = json.loads(req.content)
        assert body["reasoning_effort"] == "none" and body["temperature"] == 0
        assert body["messages"] == [dict(role="user", content="synthetic")]
        delta = {"content": '["ask"]'}
        if issue == "reasoning":
            delta["reasoning"] = "unexpected"
        rows = [
            dict(
                model=H20 if issue != "wrong_model" else "other",
                choices=[dict(delta=delta, finish_reason="stop")],
            )
        ]
        if issue != "no_usage":
            rows.append(
                dict(
                    model=H20,
                    choices=[],
                    usage=dict(prompt_tokens=50, completion_tokens=4),
                )
            )
        data = "".join("data: " + json.dumps(r) + "\n\n" for r in rows)
        if issue != "missing_end":
            data += "data: [DONE]\n\n"
        return httpx.Response(200, text=data)

    with httpx.Client(
        base_url="http://test", transport=httpx.MockTransport(handle)
    ) as client:
        if issue == "ok":
            m, a = vllm(client, "synthetic")
            assert a == '["ask"]' and m["output_tokens"] == 4 and m["stop"] == "stop"
        else:
            with pytest.raises(ValueError):
                vllm(client, "synthetic")


def test_same_input_on_later_cases():
    left = load(DATA, "later", "none")
    right = load(DATA, "later", "h20")
    assert len(left) == len(right) == 8
    assert [r["text"] for r, _ in left] == [r["text"] for r, _ in right]
    assert sum(s["correct"] for _, s in left) == 7
    assert sum(s["correct"] for _, s in right) == 4


def test_choice_can_hide_bad_decisions():
    groups = short_rows(DATA / "short.jsonl")
    for group, invalid, wrong in ((False, 5, 1), (True, 0, 5)):
        rows = groups[group]
        assert len(rows) == 50
        assert sum(s["correct"] for _, s in rows) == 42
        assert sum(s["invalid"] for _, s in rows) == invalid
        assert sum(s["wrong_change"] for _, s in rows) == wrong
        assert all(key(r["case"]) == ["ask"] for r, s in rows if s["wrong_change"])


@pytest.mark.parametrize("change", ["missing", "text", "choice", "timing", "order"])
def test_bad_pair(tmp_path, change):
    rows = [
        json.loads(line) for line in (DATA / "short.jsonl").read_text().splitlines()
    ]
    if change == "missing":
        rows.pop()
    elif change == "text":
        rows[1]["text"] += "!"
    elif change == "choice":
        rows[0]["metrics"]["structured"] = True
    elif change == "timing":
        rows[0]["metrics"]["done_ms"] = 0
    elif change == "order":
        rows.reverse()
    path = tmp_path / "test.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows))
    with pytest.raises(ValueError):
        short_rows(path)


def test_fallback_uses_only_rejection_not_answer_key(tmp_path):
    rows = fallback(DATA)
    assert sum(r["retry"] for r, _ in rows) == 7
    assert len(rows) == 18 and all(s["correct"] for _, s in rows)
    for mode in ("single", "later"):
        for provider in ("none", "h20"):
            name = f"{mode}-{provider}.jsonl"
            lines = (DATA / name).read_text().splitlines()
            if name == "single-h20.jsonl":
                row = json.loads(lines[0])
                row["answer"] = '["cancel","D19",5]'
                lines[0] = json.dumps(row)
            (tmp_path / name).write_text("\n".join(lines))
    first, score = fallback(tmp_path)[0]
    assert not first["retry"] and score["wrong_change"] == 1 and not score["correct"]


def test_truncated_cannot_be_used_as_a_valid_decision():
    row = load(DATA, "single", "h20")[0][0]
    row["metrics"]["stop"] = "length"
    assert assess(row)["invalid"] == "truncated"
