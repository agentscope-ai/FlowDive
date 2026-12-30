"""Compare serial and overlapping file handoff on a private offscreen Mac form."""

import argparse
import asyncio
import csv
from contextlib import asynccontextmanager
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from bench.delegate_gate import Gate, Run

WORKER = Path(__file__).with_name("quote_fixture.py").resolve()
RUN = Run("sample", "D7", 1, 1)


def snapshot(session_root, run, shift):
    folder = session_root / run.task / f"v{run.revision}" / f"attempt-{run.attempt}"
    (folder / "materials").mkdir(parents=True)
    (folder / "out").mkdir()
    (folder / "history.md").write_text(
        "T0051 只看含税总价，按最低价算差额。\n"
        "T0061 将最低含税总价填到采购表 B4。[报价](materials/quotes.csv)\n"
        "delegate:对比报价\n"
    )
    (folder / "materials/quotes.csv").write_text(
        f"供应商,未税,含税\n甲,10000,{11300 + shift}\n乙,9800,{11074 + shift}\n丙,10200,{11526 + shift}\n"
    )
    return folder


def verify(folder, shift):
    result = (folder / "out/result.md").read_text()
    comparison = (folder / "out/comparison.md").read_text()
    if result != f"乙 {11074 + shift}\n[差异表](comparison.md)\n" or comparison != (
        f"乙 {11074 + shift} +0\n甲 {11300 + shift} +226\n丙 {11526 + shift} +452\n"
    ):
        raise ValueError("Incorrect quote or attachment")
    return int(result.split()[1])


@asynccontextmanager
async def process(folder, delay):
    child = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        "-S",
        str(WORKER),
        str(delay),
        cwd=folder,
        env={},
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(5):
            if await child.stdout.readline() != b"ready\n":
                raise RuntimeError("No snapshot receipt")
            yield child
    finally:
        if child.returncode is None:
            try:
                child.terminate()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(child.wait(), 1)
            except TimeoutError:
                child.kill()
                await child.wait()


def elapsed(start):
    return round(1000 * (perf_counter() - start), 3)


class Sheet:
    def __init__(self):
        import AppKit as A
        from bench.mac_panel import Panel

        self.panel = Panel()
        self.cell = A.NSTextField.alloc().initWithFrame_(((225, 100), (200, 42)))
        self.panel.view.addSubview_(self.cell)

    def reset(self):
        self.panel.reset(0)
        self.cell.setStringValue_("")

    def focus(self):
        if not self.panel.window.makeFirstResponder_(self.cell) or not self.valid():
            raise RuntimeError("Offscreen field not ready")
        return self.panel.ticket()

    def valid(self):
        editor = self.cell.currentEditor()
        return (
            not self.panel.window.isVisible()
            and editor is not None
            and editor == self.panel.window.firstResponder()
            and not self.cell.stringValue()
            and not editor.string()
        )

    def apply(self, gate, proposal, ticket):
        before = self.panel.frame()
        valid = ticket == self.panel.ticket() and self.valid()
        if not gate.dispatch(proposal, valid):
            raise ValueError("Rejected current action")
        self.cell.setStringValue_(str(proposal.amount))
        if (
            self.cell.stringValue() != str(proposal.amount)
            or self.cell.currentEditor().string() != str(proposal.amount)
            or self.panel.frame() == before
        ):
            raise ValueError("Write or redraw failed")
        if gate.dispatch(proposal, valid):
            raise ValueError("Repeated dispatch")


async def trial(root, sheet, rep, mode, delay):
    sheet.reset()
    start = perf_counter()
    gate = Gate(RUN)
    goal = gate.goal
    data = dict(rep=rep, mode=mode, delay_ms=delay, registered_ms=elapsed(start))

    async def background():
        folder = snapshot(root, RUN, rep)
        async with process(folder, delay) as child:
            if await child.wait():
                raise RuntimeError("Quote subprocess failed")
            amount = verify(folder, rep)
            data["result_ms"] = elapsed(start)
            if not gate.receive(RUN, amount) or gate.receive(RUN, amount):
                raise ValueError("Expected one terminal delivery")

    async with asyncio.timeout(8), asyncio.TaskGroup() as group:
        job = group.create_task(background())
        if mode == "serial":
            await job
        # Simulated UI readiness, identical in both arms. Rendering is real.
        await asyncio.sleep(0.060)
        ticket = sheet.focus()
        sheet.panel.frame()
        data["prepared_ms"] = elapsed(start)
        data["early"] = int(gate.ready.is_set())
        proposal = await gate.resume(RUN, goal)
        data["resumed_ms"] = elapsed(start)
        if proposal is None or proposal.amount != 11074 + rep:
            raise ValueError("Missing or incorrect continuation")
        sheet.apply(gate, proposal, ticket)
        data["verified_ms"] = elapsed(start)
        if await gate.resume(RUN, goal) is not None:
            raise ValueError("Repeated continuation")
        data["amount"] = int(sheet.cell.stringValue())
    return data


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    sheet = Sheet()
    rng = random.Random(518)
    rows = []
    try:
        if not args.pilot:
            for mode in ("serial", "overlap"):
                with TemporaryDirectory() as directory:
                    await trial(Path(directory), sheet, 10, mode, 0)
        for rep in range(1 if args.pilot else 6):
            cases = [(mode, d) for d in (0, 250) for mode in ("serial", "overlap")]
            rng.shuffle(cases)
            for mode, delay in cases:
                with TemporaryDirectory() as directory:
                    rows.append(await trial(Path(directory), sheet, rep, mode, delay))
    finally:
        sheet.panel.close()
    fields = "rep mode delay_ms registered_ms result_ms prepared_ms early resumed_ms verified_ms amount".split()
    writer = csv.DictWriter(sys.stdout, fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    asyncio.run(main())
