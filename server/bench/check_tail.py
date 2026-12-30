"""Offline matched analysis of optional post-stop prefill. No live service required."""

import argparse
from pathlib import Path
from statistics import median

from bench.adaptive import SCENES, SIZES
from bench.tail_plan import ARMS, EXTRA, groups
from bench.check_adaptive import correct, gpu_ms, verify
from bench.check_pipeline import read

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/mac-tail.jsonl"


def validate(rows):
    plan = list(groups(SIZES, SCENES))
    if len(rows) != 2 + sum(len(cases) + 1 for _, _, cases in plan):
        raise ValueError("Missing or duplicate group")
    estimates = {}
    for idx, size in enumerate(SIZES):
        row = rows[idx]
        verify(row)
        if not (
            row["kind"] == "calibration"
            and row["nonce"] == 818000 + idx
            and row["policy"] == "image"
            and row["size"] == size
            and correct(row)
        ):
            raise ValueError("Unverified calibration")
        estimates[size] = row["observations"][0]["tokens"]
    it = iter(rows[2:])
    nonce = 812000
    for rep, policy, cases in plan:
        for size, scene in cases:
            row = next(it)
            if (
                row["kind"],
                row["nonce"],
                row["policy"],
                row["rep"],
                row["scene"],
                row["size"],
                row["estimate"],
            ) != ("sample", nonce, policy, rep, scene, size, estimates[size]):
                raise ValueError("Unpaired trial")
            verify(row)
            nonce += 1
        meter = next(it)
        if (meter["kind"], meter["policy"], meter["rep"]) != ("meter", policy, rep):
            raise ValueError("Missing energy window")
        gpu_ms(meter)


def report(rows):
    validate(rows)
    data = [r for r in rows if r["kind"] == "sample"]

    def key(r):
        return r["rep"], r["size"], r["scene"]

    baseline = {key(r): r for r in data if r["policy"] == "adaptive"}
    for policy in ARMS:
        group = [r for r in data if r["policy"] == policy]
        meter = [r for r in rows if r["kind"] == "meter" and r["policy"] == policy]
        tails = [(r, o) for r in group for o in r["observations"] if o["tail"]]
        print(
            policy,
            "correct",
            sum(map(correct, group)),
            "observations",
            sum(len(r["observations"]) for r in group),
            "tail",
            len(tails),
            "outdated",
            sum(o["index"] + 1 < len(r["changes"]) for r, o in tails),
            "completed by final",
            sum(o["done_ms"] <= r["wake_ms"] for r, o in tails),
        )
        print(
            "J and approximate busy ms per task",
            round(sum(w["energy_mj"] for w in meter) / 1000 / len(group), 2),
            round(sum(gpu_ms(w) for w in meter) / len(group), 2),
        )
        good = [r for r in group if correct(r)]
        print(
            "median from voice end, final",
            *[
                round(median(r["received_ms"] - r["clock"][t] for r in good), 1)
                for t in ("end", "final")
            ]
            if good
            else [],
        )
        print(
            "total KB",
            round(
                sum(
                    r["reply"]["size"] + sum(o["size"] for o in r["observations"])
                    for r in group
                )
                / 1000,
                1,
            ),
            "KV hits",
            sum(r["reply"]["cached"] > 0 for r in group),
            "tail KV hits",
            sum(r["reply"]["cached"] > 0 for r, o in tails),
            "tail registered by formal request",
            sum(not r["reply"]["inline"] for r, o in tails),
        )
        for label, include in (
            ("all", lambda r: True),
            ("original five", lambda r: r["scene"] in SCENES),
            (
                "single late update, cross",
                lambda r: r["size"] == "cross"
                and r["scene"] in ("late", "surprise", "post"),
            ),
            (
                "single late update, short",
                lambda r: r["size"] == "short"
                and r["scene"] in ("late", "surprise", "post"),
            ),
            ("replaced after VAD", lambda r: r["scene"] in ("motion", "double")),
        ):
            differences = [
                baseline[key(r)]["received_ms"] - r["received_ms"]
                for r in good
                if correct(baseline[key(r)]) and include(r)
            ]
            if differences:
                print(
                    label,
                    "n, wins, median gain",
                    len(differences),
                    sum(v > 0 for v in differences),
                    round(median(differences), 1),
                )
        for size in SIZES:
            for scene in (*SCENES, *EXTRA):
                batch = [
                    r
                    for r in group
                    if r["scene"] == scene
                    and r["size"] == size
                    and correct(r)
                    and correct(baseline[key(r)])
                ]
                gains = [
                    baseline[key(r)]["received_ms"] - r["received_ms"] for r in batch
                ]
                print(
                    size,
                    scene,
                    "ms",
                    [round(r["received_ms"] - r["clock"]["final"], 1) for r in batch],
                    "paired gain",
                    round(median(gains), 1) if gains else None,
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    report(read(parser.parse_args().archive))
