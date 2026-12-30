"""Synthetic quote correction on one Mac. Two fixed text requests, no agent loop."""

import argparse
import asyncio
from dataclasses import replace
import json
from pathlib import Path
import secrets
from time import perf_counter

from bench import qwen_writing as writing
from bench.delegate_gate import Slots
from bench.delegate_replay import RUN, Sheet
from bench.handoff import files

NEW = replace(RUN, revision=2)
CORRECTION = "T0062 改一下，运费也算进去。按含税总价加整单运费重新排名和计算差额。用新最低价填 B4，别提交。"
ARCHIVE = Path(__file__).resolve().parents[1] / "docs/delegate-revision"


def folder(root, run):
    return root / run.task / f"v{run.revision}" / f"attempt-{run.attempt}"


def material(ref, run):
    history, quotes = writing.material(1)
    before, hint = history.split("delegate:")
    if run == NEW:
        before += CORRECTION + "\n"
    return (
        before + f"本次编号为 {ref}-V{run.revision}，正文保留编号。\ndelegate:" + hint,
        quotes,
    )


def verify_files(root, ref, run):
    path = folder(root, run)
    expected = material(ref, run)
    if (path / "history.md").read_text() != expected[0] or (
        path / "materials/quotes.csv"
    ).read_text() != expected[1]:
        raise ValueError("Changed snapshot")
    brief = (path / "out/result.md").read_text()
    table = (path / "out/comparison.md").read_text()
    amount = writing.check_table(brief + "\n" + table, run.revision)
    if (
        f"{ref}-V{run.revision}" not in brief
        or str(amount) not in brief
        or "[报价对比](comparison.md)" not in brief
    ):
        raise ValueError("Invalid revision or conclusion")
    return amount


async def live(root, env, sheet):
    slots = Slots()
    slots.enqueue(RUN)
    old = slots.active[RUN]
    sheet.reset()
    ticket = sheet.focus()
    ref = "FD-" + secrets.token_hex(3).upper()
    record = dict(ref=ref, task=RUN.task, arrivals=[], writes=[])
    started = asyncio.Event()
    start = perf_counter()

    def now():
        return writing.elapsed(start)

    def save():
        (root / "trace.json").write_text(json.dumps(record, indent=2) + "\n")

    async def worker(run):
        path = folder(root, run)
        history, quotes = material(ref, run)
        (path / "materials").mkdir(parents=True)
        (path / "history.md").write_text(history)
        (path / "materials/quotes.csv").write_text(quotes)
        async with files(path, "quote") as call:
            inputs = await call("read_history"), await call("read_quotes")
            if inputs != (history, quotes):
                raise ValueError("Unexpected input")
            if run == RUN:
                started.set()
            metrics, answer = await asyncio.to_thread(
                writing.generate, env, writing.format_prompt(*inputs), start, "xhigh"
            )
            await call("publish_brief", markdown=answer)
        amount = verify_files(root, ref, run)
        gate = slots.active[run]
        accepted = gate.receive(run, amount)
        record["arrivals"].append(
            dict(
                revision=run.revision,
                amount=amount,
                at_ms=now(),
                accepted=accepted,
                writer=metrics,
            )
        )
        save()
        print("receipt", run.revision, amount, accepted, now(), flush=True)
        if accepted != (run == NEW) or gate.receive(run, amount):
            raise ValueError("Stale, duplicate or missing receipt")
        # Both synthetic workers finish normally. Keep the old request alive to
        # test a late receipt even when its cancellation would be too late.
        release = slots.release_completed if accepted else slots.release_cancelled
        if not release(run, 0):
            raise ValueError("Unexpected worker lifecycle")

    async with asyncio.TaskGroup() as group:
        group.create_task(worker(RUN))
        waiter = group.create_task(old.resume(RUN, old.goal))
        await started.wait()
        await asyncio.sleep(2.5)
        if old.ready.is_set() or not sheet.valid():
            raise ValueError("Trial did not interrupt a pending quote")
        record["changed_ms"] = now()
        if not slots.enqueue(NEW):
            raise ValueError("Failed to schedule replacement")
        record["revoked_ms"] = now()
        current = slots.active[NEW]
        group.create_task(worker(NEW))
        if await waiter is not None:
            raise ValueError("Obsolete waiter received a proposal")
        record["old_wait_ended_ms"] = now()
        save()
        print("revision 2", record["changed_ms"], flush=True)
        proposal = await current.resume(NEW, current.goal)
        if proposal is None or proposal.run != NEW or proposal.amount != 11300:
            raise ValueError("Wrong proposal")
        sheet.apply(current, proposal, ticket)
        record["writes"].append(
            dict(revision=proposal.run.revision, amount=proposal.amount, at_ms=now())
        )
        if await current.resume(NEW, current.goal) is not None:
            raise ValueError("Duplicate resumption")

    record.update(
        cell=sheet.cell.stringValue(), finished_ms=now(), active=len(slots.active)
    )
    save()
    return record


def check(root):
    data = json.loads((root / "trace.json").read_text())
    arrivals = data["arrivals"]
    if data["task"] != RUN.task or sorted(r["revision"] for r in arrivals) != [1, 2]:
        raise ValueError("Missing or duplicate delivery")
    old, new = sorted(arrivals, key=lambda r: r["revision"])
    for run, row in [(RUN, old), (NEW, new)]:
        w = row["writer"]
        if not (
            row["accepted"] is (run == NEW)
            and row["amount"] == verify_files(root, data["ref"], run)
            and w["model"] == writing.MODEL
            and w["echoed_effort"] == "xhigh"
            and w["deltas"] > 0
            and w["sent_ms"]
            < w["provider_first_ms"]
            <= w["first_ms"]
            <= w["done_ms"]
            <= row["at_ms"]
        ):
            raise ValueError("Mismatch between result and receipt")
    if not (
        old["writer"]["sent_ms"]
        < data["changed_ms"]
        <= data["revoked_ms"]
        <= data["old_wait_ended_ms"]
        < old["writer"]["done_ms"]
        and data["revoked_ms"] <= new["writer"]["sent_ms"] < old["writer"]["done_ms"]
        and arrivals[0]["at_ms"] <= arrivals[1]["at_ms"] <= data["finished_ms"]
    ):
        raise ValueError("Missing overlap or invalid receipt order")
    if not (
        len(data["writes"]) == 1
        and data["writes"][0]["revision"] == 2
        and data["writes"][0]["amount"] == new["amount"]
        and new["at_ms"] <= data["writes"][0]["at_ms"] <= data["finished_ms"]
        and data["cell"] == str(new["amount"])
        and data["active"] == 0
    ):
        raise ValueError("Invalid final write")
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path)
    p.add_argument("--env-file", type=Path)
    p.add_argument("--archive", type=Path)
    args = p.parse_args()
    if args.out or args.env_file:
        if args.archive or not args.out or not args.env_file:
            p.error("Provide --out and --env-file together for two live requests")
        args.out.mkdir(mode=0o700, parents=True)
        sheet = Sheet()
        try:
            asyncio.run(live(args.out, args.env_file, sheet))
        finally:
            sheet.panel.close()
    print(json.dumps(check(args.out or args.archive or ARCHIVE), indent=2))


if __name__ == "__main__":
    main()
