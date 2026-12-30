"""Run fixed MCP I/O steps around a single text generation. No agent loop."""

import argparse
import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from bench import qwen_writing as writing
from bench.handoff_files import tools

SERVER = Path(__file__).with_name("handoff_files.py").resolve()


def config(root, mode, home):
    entry = {
        "command": sys.executable,
        "args": ["-I", "-S", str(SERVER), str(root.resolve(strict=True)), mode],
    }
    cmd = ["codex", "mcp", "list", "--json"]
    for k, v in entry.items():
        cmd.extend(["-c", f"mcp_servers.flowdive.{k}={json.dumps(v)}"])
    raw = subprocess.run(
        cmd,
        env=writing.cli_env(home),
        cwd=home,
        capture_output=True,
        check=True,
        timeout=10,
    )
    matches = [
        s for s in json.loads(raw.stdout) if s["name"] == "flowdive" and s["enabled"]
    ]
    if len(matches) != 1:
        raise ValueError("Unexpected MCP configuration")
    actual = matches[0]["transport"]
    if actual["type"] != "stdio" or any(actual[k] != v for k, v in entry.items()):
        raise ValueError("Unexpected MCP launch parameters")
    return {k: actual[k] for k in entry}


@asynccontextmanager
async def files(root, mode):
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    with TemporaryDirectory() as home:
        server = StdioServerParameters(
            **config(root, mode, home), env={"HOME": home}, cwd=home
        )
        async with stdio_client(server) as streams, ClientSession(*streams) as session:
            await session.initialize()
            names = [tool.name for tool in (await session.list_tools()).tools]
            if names != [tool["name"] for tool in tools(mode)]:
                raise ValueError("Unexpected MCP tools")

            async def call(name, reject=False, **args):
                async with asyncio.timeout(8):
                    result = await session.call_tool(name, arguments=args)
                if bool(result.is_error) != reject:
                    raise ValueError(f"Unexpected outcome from {name}")
                return result.content[0].text

            yield call


async def smoke():
    with TemporaryDirectory() as d:
        root = Path(d)
        (root / "history.md").write_text("fixture")
        for mode in ["quote", "compact"]:
            async with files(root, mode) as call:
                assert await call("read_history") == "fixture"
                await call("read_history", reject=True, path="other")
                await call("manage", reject=True)
                await call("read_quotes", reject=True)
                print(mode, "start + list + read + denials OK")


async def quote(envfile, root):
    start = time.perf_counter()
    history, quotes = writing.material(2)
    ref = "FD-" + secrets.token_hex(3).upper()
    history += f"\nT0063 本次编号为 {ref}。在正文中保留这个编号，其他要求不变。"
    (root / "materials").mkdir()
    (root / "history.md").write_text(history)
    (root / "materials/quotes.csv").write_text(quotes)
    async with files(root, "quote") as call:
        content = await call("read_history")
        table = await call("read_quotes")
        if (content, table) != (history, quotes):
            raise ValueError("Different snapshot")
        read_ms = writing.elapsed(start)
        prompt = writing.format_prompt(content, table)
        metrics, answer = await asyncio.to_thread(
            writing.generate, envfile, prompt, start, "xhigh"
        )
        if writing.check_table(answer, 2) != 11300 or ref not in answer:
            raise ValueError("Invalid prices or missing reference")
        await call("publish_brief", markdown=answer)
        stored_ms = writing.elapsed(start)
        await call("publish_brief", reject=True, markdown=answer)
    brief = (root / "out/result.md").read_text()
    details = (root / "out/comparison.md").read_text()
    if (
        ref not in brief
        or "[报价对比](comparison.md)" not in brief
        or writing.check_table(brief + "\n" + details, 2) != 11300
    ):
        raise ValueError("Incomplete handoff")
    metrics.update(read_ms=read_ms, published_ms=stored_ms, ref=ref)
    (root / "receipt.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n"
    )
    print(json.dumps(metrics), flush=True)


async def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("case", choices=["smoke", "quote"])
    cli.add_argument("--env-file", type=Path)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    if args.case == "smoke":
        await smoke()
        return
    if args.env_file is None or args.out is None:
        cli.error("Missing --env-file or --out")
    args.out.mkdir(mode=0o700)
    await quote(args.env_file, args.out)


if __name__ == "__main__":
    asyncio.run(main())
