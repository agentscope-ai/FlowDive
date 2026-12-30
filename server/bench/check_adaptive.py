"""Verify prefill decisions and estimate whole-card active time from NVML intervals."""

import argparse
from pathlib import Path
from statistics import median

from bench import tail_plan
from bench.adaptive import (
    BLOCK,
    POLICIES,
    SCENES,
    SIZES,
    QUIET_MS,
    plan,
    schedule,
    select,
)
from bench.check_pipeline import check_reply, read
from bench.overlap import judge

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/mac-adaptive.jsonl"


def gpu_ms(window):
    end = window["duration_us"]
    if end <= 0 or window["energy_mj"] <= 0:
        raise ValueError("Invalid energy window")
    last = busy_us = 0
    for stamp, pct in window["samples"]:
        if not 0 < stamp - last < 400000 or not 0 <= pct <= 100:
            raise ValueError("Invalid utilization sample")
        busy_us += (min(stamp, end) - min(last, end)) * pct / 100
        last = stamp
    if last < end:
        raise ValueError("Incomplete utilization window")
    return busy_us / 1000


def verify(row):
    size, scene, rep, policy = (row[k] for k in ("size", "scene", "rep", "policy"))
    times = schedule(rep, scene)
    frames = row["changes"]
    planned = tail_plan.frame_times(scene, times["stop"], SCENES)
    stop = row.get("stop_ms", times["stop"])
    if not times["stop"] - 0.1 <= stop <= row["wake_ms"]:
        raise ValueError("Bad VAD timing")
    if (
        row["clock"] != times
        or len(frames) != len(planned)
        or any(actual < due - 0.1 for actual, due in zip(frames, planned))
    ):
        raise ValueError("Frame schedule mismatch")
    r = row["reply"]
    check_reply(r)
    if not times["final"] - 0.1 <= row["wake_ms"] <= r["sent_ms"]:
        raise ValueError("Early request")
    ready = False
    prev = -1
    last = 0
    tail_used = False
    for obs in row["observations"]:
        idx = obs["index"]
        start = obs["start_ms"]
        if not (
            prev < idx < len(frames)
            and max(last, frames[idx]) <= start <= row["wake_ms"]
            and start <= obs["reg_ms"] <= obs["done_ms"]
        ):
            raise ValueError("Invalid observation order")
        if idx + 1 < len(frames) and start >= frames[idx + 1]:
            raise ValueError("Observed obsolete frame")
        age = start - frames[idx]
        if obs.get("tail", False):
            if (
                policy not in tail_plan.ARMS
                or start < stop
                or not tail_plan.allow(
                    policy,
                    tail_used,
                    frames[: idx + 1],
                    (row["estimate"] or 0) >= BLOCK,
                    QUIET_MS,
                )
            ):
                raise ValueError("Invalid post-VAD observation")
            tail_used = True
            action = "image" if row["estimate"] >= BLOCK else "vision"
        else:
            if policy in tail_plan.ARMS and (age < QUIET_MS - 0.01 or start >= stop):
                raise ValueError("Missing quiet period")
            action = select(
                "adaptive" if policy in tail_plan.ARMS else policy,
                age + 0.01,
                start >= stop,
                row["estimate"],
            )
        if action != obs["mode"] or (action == "image") != (obs["tokens"] is not None):
            raise ValueError("Wrong prefill depth")
        if idx == len(frames) - 1 and obs["reg_ms"] <= r["sent_ms"]:
            ready = True
        prev = idx
        last = obs["done_ms"]
    if not r["inline"] and not ready:
        raise ValueError("Missing current image")
    if policy in ("image", "vision") and not row["observations"]:
        raise ValueError("No fixed prefill")
    if row["status"] != "sent":
        if row["calls"] or row["received_ms"] is not None or row["verified"]:
            raise ValueError("Rejected click landed")
        return
    if not (
        row["calls"] == 1
        and row["duplicate"] == "stale"
        and r["done_ms"] <= row["received_ms"] <= row["verified_ms"]
        and row["verified"]
    ):
        raise ValueError("Unverified action")
    if (
        row["blue"] != (rep + (*SCENES, *tail_plan.EXTRA).index(scene)) % 2
        or judge(r["answer"], r["stop"], row["selected"]) != "correct"
    ):
        raise ValueError("Inconsistent button")


def validate(rows):
    groups = list(plan())
    if len(rows) != len(SIZES) + sum(1 + len(cases) for _, _, cases in groups):
        raise ValueError("Expected two calibrations and twelve metered groups")
    records = iter(rows)
    prefix = {}
    for size in SIZES:
        row = next(records)
        if (
            row["kind"] != "calibration"
            or row["size"] != size
            or row["policy"] != "image"
        ):
            raise ValueError("Missing pilot length")
        verify(row)
        if not correct(row) or row["estimate"] is not None:
            raise ValueError("Invalid calibration")
        prefix[size] = row["observations"][0]["tokens"]
    nonce = 741000
    for rep, policy, cases in groups:
        for size, scene in cases:
            row = next(records)
            if row["kind"] != "sample" or (
                row["rep"],
                row["policy"],
                row["size"],
                row["scene"],
                row["nonce"],
                row["estimate"],
            ) != (rep, policy, size, scene, nonce, prefix[size]):
                raise ValueError("Unpaired observation")
            verify(row)
            nonce += 1
        meter = next(records)
        if (meter["kind"], meter["rep"], meter["policy"]) != ("meter", rep, policy):
            raise ValueError("Unmatched meter")
        gpu_ms(meter)


def correct(r):
    return r["status"] == "sent" and r["verified"] and r["blue"] == r["selected"]


def report(rows):
    validate(rows)
    for policy in POLICIES:
        data = [r for r in rows if r["policy"] == policy and r["kind"] == "sample"]
        hits = [r for r in data if correct(r)]
        windows = [r for r in rows if r["policy"] == policy and r["kind"] == "meter"]
        obs = [o for r in data for o in r["observations"]]
        obsolete = [
            o
            for r in data
            for o in r["observations"]
            if o["index"] != len(r["changes"]) - 1
        ]
        print(
            policy,
            "correct",
            len(hits),
            "observations, obsolete, full, KV hits",
            len(obs),
            len(obsolete),
            sum(o["mode"] == "image" for o in obs),
            sum(r["reply"]["cached"] > 0 for r in data),
        )
        print(
            "windows (ms, J, active ms)",
            [
                (
                    round(w["duration_us"] / 1000),
                    round(w["energy_mj"] / 1000, 1),
                    round(gpu_ms(w), 1),
                )
                for w in windows
            ],
        )
        print(
            "post-final, post-voice median ms",
            *[
                round(median(r["received_ms"] - r["clock"][origin] for r in hits), 1)
                for origin in ("final", "end")
            ],
        )
        print(
            "meter totals, J and estimated active ms",
            round(sum(w["energy_mj"] for w in windows) / 1000, 1),
            round(sum(gpu_ms(w) for w in windows), 1),
            "post-final KB",
            round(sum(r["reply"]["size"] for r in data) / 1000, 1),
            "obsolete image prefix tokens",
            sum(o["tokens"] or 0 for o in obsolete),
        )
        for size in SIZES:
            print(
                size,
                {
                    scene: [
                        round(r["received_ms"] - r["clock"]["final"])
                        for r in hits
                        if (r["scene"], r["size"]) == (scene, size)
                    ]
                    for scene in SCENES
                },
            )

    by_case = {
        (r["rep"], r["size"], r["scene"], r["policy"]): r
        for r in rows
        if r["kind"] == "sample"
    }
    for policy in ("direct", "vision", "image"):
        matches = [
            (a, by_case[rep, size, scene, policy])
            for (rep, size, scene, p), a in by_case.items()
            if p == "adaptive"
        ]
        for name, scenes in (
            ("all", SCENES),
            ("stable", ("still", "settle")),
            ("motion", ("motion",)),
            ("surprise", ("surprise",)),
            ("late", ("late",)),
        ):
            gains = [
                b["received_ms"] - a["received_ms"]
                for a, b in matches
                if correct(a) and correct(b) and a["scene"] in scenes
            ]
            if gains:
                print(
                    "adaptive against",
                    policy,
                    name,
                    "pairs, wins, median gain ms",
                    len(gains),
                    sum(g > 0 for g in gains),
                    round(median(gains), 1),
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    report(read(parser.parse_args().archive))
