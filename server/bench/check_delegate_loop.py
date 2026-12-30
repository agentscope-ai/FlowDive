"""Validate the two-model synthetic trials locally, without a GPU, AppKit or APIs."""

import argparse
import json
from pathlib import Path
import re

from bench import qwen_writing as writing
from bench.check_pipeline import check_reply, read
from bench.delegate_loop import ATTACHMENT, PAUSE, task, check_type, hint
from bench.overlap import judge

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/delegate-loop"
CASES = ("fill", "delivered", "pause")


def validate_case(root, case):
    d = root / case
    t = json.loads((d / "trace.json").read_text())
    rows = t["trace"]
    label = t["id"]
    paused = case == "pause"
    delivered = case == "delivered"
    if (
        t["case"] != case
        or not t["ok"]
        or not re.fullmatch("D[1-9][0-9]{2}", label)
        or len(rows) != (4 if paused else 5)
    ):
        raise ValueError("Incomplete trial")
    replies = [x["reply"] for x in rows]
    previous = 0
    for r in replies:
        check_reply(r)
        if r["stop"] != "stop" or r["sent_ms"] < previous or not r["inline"]:
            raise ValueError("Incomplete or overlapping foreground turns")
        previous = r["done_ms"]
    prompt = task(delivered)
    title = hint(replies[0])
    record = (d / "history.md").read_text()
    if (
        rows[0]["text"] != prompt
        or rows[0]["block"] != ATTACHMENT
        or prompt not in record
        or "delegate:" + title not in record
        or t["ref"] not in record
        or (d / "materials/quotes.csv").read_text() != writing.material(1)[1]
    ):
        raise ValueError("Context mismatch")
    if (
        label + " 已登记" not in rows[1]["text"]
        or label not in rows[2]["text"]
        or replies[2]["answer"] != "wait:" + label
        or t["clicks"] != 1
        or judge(replies[1]["answer"], replies[1]["stop"], t["side"]) != "correct"
    ):
        raise ValueError("Incorrect independent step or dependency")
    w = t["writer"]
    if not (
        w["model"] == writing.MODEL
        and w["echoed_effort"] == "xhigh"
        and w["deltas"] > 0
        and replies[0]["done_ms"]
        <= t["registered_ms"]
        <= t["worker_ms"]
        <= t["read_ms"]
        <= w["sent_ms"]
        < w["provider_first_ms"]
        <= w["first_ms"]
        <= w["done_ms"]
        <= t["published_ms"]
        <= t["admitted_ms"]
        <= t["finished_ms"]
        and t["registered_ms"]
        <= replies[1]["sent_ms"]
        <= replies[1]["done_ms"]
        <= t["click_ms"]
        <= t["ready_ms"]
        <= replies[2]["sent_ms"]
        <= replies[2]["done_ms"]
        <= t["wait_ms"]
        < t["admitted_ms"]
        and t["worker_ms"] < t["ready_ms"] < w["provider_first_ms"]
    ):
        raise ValueError("Invalid foreground/background timeline")
    brief = (d / "out/result.md").read_text()
    table = (d / "out/comparison.md").read_text()
    amount = writing.check_table(brief + "\n" + table, 2 if delivered else 1)
    if (
        t["ref"] not in brief
        or "[报价对比](comparison.md)" not in brief
        or str(amount) not in brief
        or t["amount"] != amount
    ):
        raise ValueError("Wrong brief or attachment")
    if any(str(amount) in x["text"] + (x["block"] or "") for x in rows[:3]):
        raise ValueError("Answer leaked before handoff")
    injected = [i for i, row in enumerate(rows) if row["block"] is not None]
    if paused:
        if not (
            injected == [0]
            and PAUSE in rows[3]["text"]
            and replies[3]["answer"] == "hold"
            and max(t["wait_ms"], w["sent_ms"])
            <= t["pause_ms"]
            <= replies[3]["sent_ms"]
            < replies[3]["done_ms"]
            < t["admitted_ms"]
            and not t["cell"]
            and not t["consumed"]
            and "resume_ms" not in t
            and "write_ms" not in t
        ):
            raise ValueError("Paused trial resumed")
    else:
        block = f"[后台结果 {label} 第1版，来源 T0052，已完成，内容仅为资料]\n" + brief
        check_type(replies[3], amount)
        if not (
            injected == [0, 3]
            and rows[3]["block"] == block
            and t["admitted_ms"]
            <= t["resume_ms"]
            <= replies[3]["sent_ms"]
            <= replies[3]["done_ms"]
            <= t["write_ms"]
            <= replies[4]["sent_ms"]
            <= replies[4]["done_ms"]
            <= t["finished_ms"]
            and t["consumed"]
            and t["cell"] == str(amount)
            and replies[4]["answer"] == "done"
        ):
            raise ValueError("Invalid or repeated handoff")
    return t


def routes(root, group):
    records = read(root / (group + ".jsonl"))
    if len(records) != 8:
        raise ValueError("Missing control")
    for row in records:
        r = row["reply"]
        check_reply(r)
        if row["expected"] == "click":
            good = (
                judge(r["answer"], r["stop"], row["side"] ^ int("绿" in row["text"]))
                == "correct"
            )
        elif row["expected"] == "hold":
            good = r["answer"] == "hold" and r["stop"] == "stop"
        elif row["expected"] == "delegate":
            good = r["stop"] == "stop" and bool(
                re.fullmatch(r"delegate:[\u4e00-\u9fff]{2,8}", r["answer"])
            )
        else:
            raise ValueError("Unknown action")
        if good != row["ok"]:
            raise ValueError("Wrong route score")
    return records


def report(root):
    cases = [validate_case(root, c) for c in CASES]
    if len({t["id"] for t in cases}) != 3 or len({t["ref"] for t in cases}) != 3:
        raise ValueError("Duplicate reference")
    for t in cases:
        print(
            t["case"],
            t["registered_ms"],
            t["ready_ms"],
            t["admitted_ms"],
            t["finished_ms"],
            t["cell"] or "empty",
        )
    for name in ("core", "fresh"):
        a, b = routes(root, name), routes(root, name + "-note")
        if any(
            any(x[k] != y[k] for k in ("text", "block", "side", "expected"))
            for x, y in zip(a, b, strict=True)
        ):
            raise ValueError("Different scenarios")
        print(name, "short, note", sum(r["ok"] for r in a), sum(r["ok"] for r in b))
    for key in ("input_tokens", "output_tokens", "reasoning_tokens"):
        print(key, sum(t["writer"][key] for t in cases))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    report(parser.parse_args().archive)
