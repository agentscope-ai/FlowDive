"""No external calls. Validate the archived reports and the local relay."""

import csv
from contextlib import contextmanager
import json
from pathlib import Path
from types import SimpleNamespace
import time

import httpx
import pytest

from bench import qwen_writing as lab

DOCS = Path(__file__).resolve().parents[1] / "docs"


@pytest.mark.parametrize("effort", ("medium", "xhigh"))
def test_reports_follow_the_latest_basis(effort):
    with (DOCS / "qwen-writing.csv").open() as stream:
        rows = [r for r in csv.DictReader(stream) if r["echoed_effort"] == effort]
    suffix = "-xhigh" if effort == "xhigh" else ""
    assert [r["revision"] for r in rows] == ["1", "2"]
    for row, name, supplier, amount, cell in zip(
        rows,
        ("tax", "delivered"),
        ("乙", "甲"),
        (11074, 11300),
        ("11074", ""),
        strict=True,
    ):
        text = (DOCS / f"qwen-{name}{suffix}.md").read_text()
        assert lab.check_table(text, int(row["revision"])) == amount
        assert supplier in text.split("##")[0]
        assert row["cell"] == cell and int(row["amount"]) == amount
        assert row["model"] == lab.MODEL
        assert int(row["deltas"]) > 1
        assert (
            float(row["prepared_ms"])
            < float(row["provider_first_ms"])
            < float(row["first_ms"])
            < float(row["done_ms"])
            <= float(row["verified_ms"])
        )
        with pytest.raises(ValueError):
            lab.check_table(text, 3 - int(row["revision"]))
        with pytest.raises(ValueError):
            lab.check_table(text.replace(str(amount), "1"), int(row["revision"]))


def test_send_only_expected_prompt(monkeypatch, tmp_path):
    prompt = lab.writing_prompt(1)
    item = dict(role="user", content=[dict(type="input_text", text=prompt)])

    def run(args, **kwargs):
        assert kwargs["env"]["CODEX_HOME"] == str(tmp_path)
        assert "DASHSCOPE_API_KEY" not in kwargs["env"]
        return SimpleNamespace(
            stdout=json.dumps([{"role": "developer", "content": "local"}, item])
        )

    monkeypatch.setattr(lab.subprocess, "run", run)
    assert lab.render(str(tmp_path), prompt) == [item]
    with pytest.raises(ValueError, match="prompt shape"):
        lab.render(str(tmp_path), "mismatch")


def test_relay_one_fixed_body_only(monkeypatch):
    body = {"model": lab.MODEL, "input": "synthetic"}
    calls = []

    @contextmanager
    def fake_stream(method, endpoint, **kwargs):
        assert method == "POST" and endpoint == lab.ENDPOINT
        assert kwargs["headers"]["Authorization"] == "Bearer fake.key"
        calls.append(json.loads(kwargs["content"]))
        yield httpx.Response(200, content=b"data: [DONE]\n\n")

    monkeypatch.setattr(lab.httpx, "stream", fake_stream)
    with lab.provider("fake.key", body, time.perf_counter(), {}) as (token, url):
        with httpx.Client(trust_env=False, timeout=3) as client:
            assert client.post(url, json=body).status_code == 403
            client.headers["Authorization"] = "Bearer " + token
            assert client.post(url, json={}).status_code == 400
            assert client.post(url, json=body).status_code == 200
            assert client.post(url, json=body).status_code == 409
    assert calls == [body]


def test_small_sse_packet_timing():
    with (DOCS / "qwen-stream.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 6
    for row in rows:
        span = float(row["four_ms"]) - float(row["one_ms"])
        assert span > 300 if row["mode"] == "direct" else span < 5
