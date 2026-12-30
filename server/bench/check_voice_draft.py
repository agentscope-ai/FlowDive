"""Validate paired ASR event replays and report latency and extra actions separately."""

import argparse
from pathlib import Path
from statistics import median

from bench.check_pipeline import check_reply, read
from bench.overlap import judge
from bench.voice_draft import MODES, TRACES, eligible, normalize, plan

ARCHIVE = TRACES.with_name("mac-voice-draft.jsonl")


def check_case(case, trace):
    turns = case["turns"]
    mode = case["mode"]
    events = trace["events"]
    base = events[0]["ms"]

    def times(kind):
        return [e["ms"] - base for e in events if e["kind"] == kind]

    def matched(recorded, timeline):
        if len(recorded) != len(timeline) or any(
            not -1 <= a - b <= case["jitter_ms"] + 0.1
            for a, b in zip(recorded, timeline)
        ):
            raise ValueError("Event replay mismatch")

    matched(case["onsets"], times("onset"))
    matched(case["ends"], times("end"))
    matched([t["start_ms"] for t in turns], times("start"))
    matched([t["final_ms"] for t in turns], times("final"))
    if [t["final"] for t in turns] != [
        e["text"] for e in events if e["kind"] == "final"
    ]:
        raise ValueError("Mismatched transcript")
    clicks = 0
    for i, t in enumerate(turns):
        warm = t["warm"]
        if not (
            t["start_ms"] <= warm["reg_ms"] <= warm["done_ms"]
            and t["end_ms"] == case["ends"][i] <= t["final_ms"]
            and t["voice"] == i + 1
        ):
            raise ValueError("Invalid voice or observation")
        candidate = t.get("candidate")
        direct = t.get("direct")
        if candidate:
            partials = [
                e
                for e in events
                if e["kind"] == "partial"
                and times("start")[i] <= e["ms"] - base <= times("final")[i]
            ]
            trigger = next(
                (j for j, e in enumerate(partials) if eligible(e["text"])), None
            )
            if (
                mode == "final"
                or trigger is None
                or partials[trigger]["text"] != t["partial"]
            ):
                raise ValueError("Unauthorized draft input")
            matched([t["partial_ms"]], [partials[trigger]["ms"] - base])
            if not t["partial_ms"] <= candidate["sent_ms"] < t["final_ms"]:
                raise ValueError("Draft did not precede final")
            if t["revised"] != any(
                normalize(e["text"]) != normalize(t["partial"])
                for e in partials[trigger + 1 :]
            ):
                raise ValueError("Untracked revision")
        if t["use"] and (
            not candidate
            or direct
            or t["revised"]
            or "refresh_ms" in t
            or normalize(t["partial"]) != normalize(t["final"])
        ):
            raise ValueError("Stale candidate reused")
        if direct and direct["sent_ms"] < t["final_ms"]:
            raise ValueError("Early final request")
        for reply in (candidate, direct):
            if reply:
                check_reply(reply)
                if not reply["inline"] and reply["sent_ms"] < warm["reg_ms"]:
                    raise ValueError("Missing registration")
        if case["scene"] == "swap" and (
            not direct
            or not direct["inline"]
            or not t["final_ms"] <= t["refresh_ms"] <= direct["sent_ms"]
        ):
            raise ValueError("Missing new picture")
        if t["status"] == "superseded":
            if (
                "receipt_ms" in t
                or len(case["onsets"]) <= i + 1
                or case["onsets"][i + 1] > t.get("check_ms", t["final_ms"])
            ):
                raise ValueError("Unsupported interruption")
            continue
        r = candidate if t["use"] else direct
        guard = 200 if t["use"] and mode == "guard" else 0
        if (
            t["status"] != "sent"
            or not r
            or not (
                max(t["final_ms"] + guard, r["done_ms"])
                <= t["check_ms"]
                <= t["receipt_ms"]
                <= t["verified_ms"]
                and t["duplicate"] == "stale"
                and 0 <= t["pixel"] < 40
            )
        ):
            raise ValueError("Premature or unverified action")
        if len(case["onsets"]) > i + 1 and t["receipt_ms"] >= case["onsets"][i + 1]:
            raise ValueError("Action after new speech")
        blue = (case["rep"] % 2) ^ int(case["scene"] == "swap")
        expected = blue ^ int(t["final"].rfind("绿") > t["final"].rfind("蓝"))
        if (
            t["blue"] != blue
            or t["side"] != expected
            or judge(r["answer"], r["stop"], expected) != "correct"
        ):
            raise ValueError("Wrong button")
        clicks += 1
    if clicks != case["calls"] or not clicks or turns[-1]["status"] != "sent":
        raise ValueError("Missing or duplicate callback")


def validate(rows, traces=TRACES):
    cases = plan(traces)
    if len(rows) != len(cases):
        raise ValueError("Missing or repeated case")
    for j, (row, (trace, scene, mode)) in enumerate(zip(rows, cases, strict=True)):
        if row["kind"] != "draft" or (
            row["nonce"],
            row["rep"],
            row["gap"],
            row["scene"],
            row["mode"],
        ) != (424000 + j, trace["rep"], trace["gap"], scene, mode):
            raise ValueError("Mismatched case")
        check_case(row, trace)


def report(rows):
    validate(rows)
    print("max jitter", max(r["jitter_ms"] for r in rows))
    for mode in MODES:
        subset = [r for r in rows if r["mode"] == mode]
        turns = [t for r in subset for t in r["turns"]]
        print(
            mode,
            "candidate, direct, selected, committed, extra",
            sum("candidate" in t for t in turns),
            sum("direct" in t for t in turns),
            sum(t["use"] for t in turns),
            sum("receipt_ms" in t and t["use"] for t in turns),
            sum(r["calls"] - 1 for r in subset),
        )
        for scene, gap in (
            ("single", 0),
            ("swap", 0),
            ("correction", 200),
            ("correction", 500),
            ("correction", 700),
        ):
            cases = [r for r in subset if (r["scene"], r["gap"]) == (scene, gap)]
            times = [r["turns"][-1] for r in cases]
            values = [round(t["receipt_ms"] - t["end_ms"], 2) for t in times]
            print(scene, gap, values, median(values), [r["calls"] for r in cases])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    report(read(parser.parse_args().archive))
