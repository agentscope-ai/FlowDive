"""Tool-free synthetic writing with the installed Codex CLI and Bailian Responses."""

import argparse
import asyncio
import csv
import re
from contextlib import contextmanager
import json
import os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import secrets
from threading import Lock, Thread
import subprocess
import tempfile
import time

import httpx

from bench.delegate_gate import Gate, Run
from bench.delegate_replay import Sheet

MODEL = "qwen3.8-max"
ENDPOINT = "https://dashscope.aliyuncs.com/compatible-mode/v1/responses"


def cli_env(home):
    return dict(PATH=os.environ["PATH"], HOME=home, CODEX_HOME=home, LANG="en_US.UTF-8")


def render(home, prompt):
    result = subprocess.run(
        ["codex", "debug", "prompt-input", "-c", f'model="{MODEL}"', prompt],
        env=cli_env(home),
        cwd=home,
        capture_output=True,
        check=True,
        timeout=15,
    )
    messages = json.loads(result.stdout)
    last = messages[-1]
    content = last["content"]
    if (
        last["role"] != "user"
        or len(content) != 1
        or content[0]["type"] != "input_text"
        or content[0]["text"] != prompt
    ):
        raise ValueError("Unexpected CLI prompt shape")
    # Forward only the fixed fixture. Drop CLI metadata and local environment.
    return [
        {
            "role": "user",
            "content": [{"type": "input_text", "text": content[0]["text"]}],
        }
    ]


@contextmanager
def provider(key, body, start, observed):
    """Only the requested synthetic payload may use this one-shot credential."""
    local_token = secrets.token_hex(24)
    used = False
    lock = Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            nonlocal used
            self.connection.settimeout(10)
            if (
                self.path != "/responses"
                or self.headers.get("Authorization") != "Bearer " + local_token
            ):
                return self.send_error(403)
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 64 * 1024:
                return self.send_error(400)
            content = self.rfile.read(length)
            if json.loads(content) != body:
                return self.send_error(400)
            with lock:
                if used:
                    return self.send_error(409)
                used = True
            try:
                with httpx.stream(
                    "POST",
                    ENDPOINT,
                    content=content,
                    trust_env=False,
                    timeout=150,
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": "Bearer " + key,
                    },
                ) as response:
                    self.send_response(response.status_code)
                    self.send_header(
                        "Content-Type",
                        response.headers.get("Content-Type", "text/event-stream"),
                    )
                    self.end_headers()
                    suffix = b""
                    for block in response.iter_bytes():
                        data = suffix + block
                        for name, marker in (
                            ("provider_first_ms", b"response.output_text.delta"),
                            ("provider_done_ms", b"response.completed"),
                        ):
                            if marker in data:
                                if name not in observed:
                                    observed[name] = elapsed(start)
                                    print(name, observed[name], flush=True)
                        suffix = data[-30:]
                        self.wfile.write(block)
            except (httpx.HTTPError, OSError):
                self.close_connection = True

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        thread.start()
        try:
            yield local_token, "http://127.0.0.1:%d/responses" % server.server_port
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def proxy(home, key, upstream):
    info = Path(home) / "proxy.json"
    child = subprocess.Popen(
        [
            "codex",
            "responses-api-proxy",
            "--server-info",
            str(info),
            "--upstream-url",
            upstream,
        ],
        env=cli_env(home),
        cwd=home,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        with child.stdin:
            child.stdin.write(key.encode("ascii") + b"\n")
        for _ in range(200):
            if child.poll() is not None:
                raise RuntimeError("CLI proxy exited early")
            if info.is_file() and info.stat().st_size:
                yield (
                    "http://127.0.0.1:%d/v1/responses"
                    % json.loads(info.read_text())["port"]
                )
                return
            time.sleep(0.025)
        raise TimeoutError("CLI proxy not ready")
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def elapsed(start):
    return round(1000 * (time.perf_counter() - start), 2)


def generate(envfile, prompt, start, effort):
    from dotenv import dotenv_values

    key = dotenv_values(envfile, interpolate=False).get("DASHSCOPE_API_KEY")
    if not key or any(c.isspace() for c in key):
        raise ValueError("Missing or invalid DASHSCOPE_API_KEY")
    with tempfile.TemporaryDirectory() as home:
        body = dict(
            model=MODEL,
            input=render(home, prompt),
            stream=True,
            store=False,
            reasoning={"effort": effort},
            max_output_tokens=8192,
        )
        pieces = []
        completed = None
        observed = {}
        with (
            provider(key, body, start, observed) as (token, upstream),
            proxy(home, token, upstream) as endpoint,
        ):
            sent = elapsed(start)
            first = None
            with httpx.stream(
                "POST", endpoint, json=body, timeout=240, trust_env=False
            ) as stream:
                if stream.status_code != 200:
                    stream.read()
                    try:
                        code = stream.json().get("error", {}).get("code")
                    except (ValueError, AttributeError):
                        code = None
                    safe = (
                        code
                        if isinstance(code, str)
                        and code.isidentifier()
                        and len(code) < 50
                        and code != key
                        else "unknown"
                    )
                    raise RuntimeError(f"Responses HTTP {stream.status_code}, {safe}")
                for line in stream.iter_lines():
                    if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                        continue
                    event = json.loads(line[5:])
                    if event["type"] == "response.output_text.delta" and event["delta"]:
                        if first is None:
                            first = elapsed(start)
                        pieces.append(event["delta"])
                    elif event["type"] == "response.completed":
                        completed = event["response"]
                        done = elapsed(start)
                    elif event["type"] in (
                        "error",
                        "response.failed",
                        "response.incomplete",
                    ):
                        details = (event.get("response") or {}).get(
                            "incomplete_details"
                        ) or {}
                        reason = details.get("reason")
                        if reason not in ("max_output_tokens", "content_filter"):
                            reason = "unknown"
                        raise RuntimeError(
                            f"Responses stream ended with {event['type']} ({reason})"
                        )
        if not completed or not pieces or completed.get("status") != "completed":
            raise ValueError("Missing final response or stream")
        answer = "".join(pieces)
        final = "".join(
            c.get("text", "")
            for m in completed["output"]
            if m["type"] == "message"
            for c in m["content"]
            if c["type"] == "output_text"
        )
        if final != answer or key in answer or completed["model"] != MODEL:
            raise ValueError("Failed final text or model identity check")
        usage = completed.get("usage") or {}
        return dict(
            model=MODEL,
            **observed,
            sent_ms=sent,
            first_ms=first,
            done_ms=done,
            deltas=len(pieces),
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
            echoed_effort=(completed.get("reasoning") or {}).get("effort"),
            reasoning_tokens=(usage.get("output_tokens_details") or {}).get(
                "reasoning_tokens"
            ),
        ), answer


def material(revision):
    history = (
        "T0051 同样采购 100 件，按含税总价比较，金额用人民币元。\n"
        "T0061 给采购负责人写一份简报，按最低价算差额。让前台把最低价填到采购表 B4。\n"
    )
    if revision == 2:
        history += "T0062 改按含税总价加整单运费比较，说明为什么推荐对象变了。先别填，只发给我看。\n"
    history += "delegate:对比报价\n[三家报价](materials/quotes.csv)"
    quotes = "供应商,数量,含税总价,整单运费\n甲,100,11300,0\n乙,100,11074,400\n丙,100,11526,0\n"
    return history, quotes


def writing_prompt(revision):
    return format_prompt(*material(revision))


def format_prompt(history, quotes):
    return f"""任务提示为“对比报价”。请用中文交付能直接阅读的采购简报，尊重用户最新口径。
只输出 Markdown 正文，以一级标题“采购简报”开头。写一段不超过 150 字的结论，指明推荐对象、金额、理由和与第二名的差额。用完整的句子，不用冒号或分号。
随后用二级标题“报价对比”和一张三列表格收尾。表头为“供应商”“比较金额（元）”“比最低价多（元）”。按比较金额从低到高排列，首列只填甲、乙或丙，金额均写纯整数，不用千分位或正号。不要加代码围栏。
只写简报。所有填表和发送操作均由前台决定，不得声称已执行。以下为合成材料。

history.md
{history}

materials/quotes.csv
{quotes}"""


def check_table(answer, revision):
    rows = []
    for line in answer.splitlines():
        match = re.fullmatch(
            r"\s*\|\s*([甲乙丙])\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*", line
        )
        if match:
            rows.append((match[1], int(match[2]), int(match[3])))
    expected = (
        [("乙", 11074, 0), ("甲", 11300, 226), ("丙", 11526, 452)]
        if revision == 1
        else [("甲", 11300, 0), ("乙", 11474, 174), ("丙", 11526, 226)]
    )
    if (
        rows != expected
        or not answer.startswith("# 采购简报")
        or "## 报价对比" not in answer
    ):
        raise ValueError("Unexpected report format or amounts")
    return rows[0][1]


async def trial(sheet, revision, envfile, root, effort):
    folder = root / f"v{revision}"
    folder.mkdir()
    gate = Gate(Run("synthetic", "D7", revision, 1))
    sheet.reset()
    start = time.perf_counter()
    async with asyncio.TaskGroup() as group:
        task = group.create_task(
            asyncio.to_thread(
                generate, envfile, writing_prompt(revision), start, effort
            )
        )
        await asyncio.sleep(0.06)
        ticket = sheet.focus()
        sheet.panel.frame()
        prepared = elapsed(start)
        if revision == 2:
            gate.change_goal()
    metrics, answer = task.result()
    (folder / "result.md").write_text(answer + "\n")
    amount = check_table(answer, revision)
    if not gate.receive(gate.run, amount) or gate.receive(gate.run, amount):
        raise ValueError("Duplicate receipt")
    action = await gate.resume(gate.run, 1)
    if revision == 1 and action:
        sheet.apply(gate, action, ticket)
    elif revision != 2 or action or not sheet.valid():
        raise ValueError("Unexpected write permission")
    metrics.update(
        revision=revision,
        prepared_ms=prepared,
        amount=amount,
        cell=sheet.cell.stringValue(),
        verified_ms=elapsed(start),
    )
    (folder / "metrics.json").write_text(json.dumps(metrics))
    print(json.dumps(metrics, ensure_ascii=False), flush=True)
    return metrics


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--effort", choices=("medium", "xhigh"), default="xhigh")
    parser.add_argument("--revision", type=int, choices=(1, 2))
    args = parser.parse_args()
    args.out.mkdir(mode=0o700)
    sheet = Sheet()
    try:
        sheet.panel.frame()
        rows = [
            await trial(sheet, revision, args.env_file, args.out, args.effort)
            for revision in ([args.revision] if args.revision else (1, 2))
        ]
        with (args.out / "writing.csv").open("x", newline="") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=list(rows[0]), lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(rows)
    finally:
        sheet.panel.close()


if __name__ == "__main__":
    asyncio.run(main())
