"""Use the configured Codex wrappers on an isolated, synthetic journal."""

import asyncio
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from flowdive import FlowDive


async def run(workspace):
    async with FlowDive(workspace={"root": str(workspace)}) as app:
        background = await app.component("background")
        journal = (await app.component("session")).open()
        journal.append(
            "user",
            "请比较报价，甲公司 1630 元，乙公司 1254 元。把较低的公司名和金额用阿拉伯数字告诉我，先别提交。",
        )
        journal.append("task", "对比报价", task="D1")
        for name, hint in (("D1", "对比报价"), ("compact", "Summarize history.md")):
            directory = journal.export(name, journal.visible())
            start = perf_counter()
            async with asyncio.timeout(110):
                answer = await background.run(
                    journal.id, name, hint, directory, compact=name == "compact"
                )
            assert "乙" in answer and "1254" in answer.replace(",", ""), name
            if name == "D1":
                assert (directory / "attempt-1/out/result.md").is_file()
                journal.append("result", answer, task="D1", outcome="completed")
            else:
                saved = (directory / "summary.md").read_text(encoding="utf-8")
                assert (
                    "D1" in saved and "乙" in saved and "1254" in saved.replace(",", "")
                )
                # Check the restriction itself. Merely mentioning submission is insufficient.
                assert re.search(
                    r"(?:不|别|勿|禁止|严禁|暂缓)[^。！？\n]{0,12}提交", saved
                ), name
            print(
                name,
                "verified",
                round(perf_counter() - start, 2),
                "seconds",
                flush=True,
            )


if __name__ == "__main__":
    if not os.getenv("DASHSCOPE_API_KEY"):
        raise SystemExit("Set DASHSCOPE_API_KEY")
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(tmp)))
