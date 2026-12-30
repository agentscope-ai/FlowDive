"""Run native tests against a local streaming DashScope fixture."""

import asyncio
import json
import os
import socket
import sys
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

ROOT = Path(__file__).resolve().parents[2]


async def main():
    requests = []
    app = FastAPI()

    @app.post("/v1/chat/completions")
    async def chat(request: Request):
        assert request.headers["authorization"] == "Bearer fake"
        body = await request.json()
        requests.append(body)
        answer = 'type:"FlowDive"' if len(requests) == 1 else "done"
        if body["enable_thinking"]:
            answer = json.dumps(
                {
                    "verdict": "complete",
                    "evidence": "text present",
                    "next_action_plan": "",
                }
            )

        async def stream():
            for part in (answer[:2], answer[2:]):
                chunk = {
                    "choices": [{"delta": {"content": part}, "finish_reason": None}]
                }
                yield f"data: {json.dumps(chunk)}\n\n"
            yield 'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
            yield "data: [DONE]\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", ws="none"))
    with socket.create_server(("127.0.0.1", 0)) as listener:
        service = asyncio.create_task(server.serve(sockets=[listener]))
        env = dict(
            os.environ,
            FLOWDIVE_PYTHON=sys.executable,
            FLOWDIVE_TEST_AGENT="1",
            FLOWDIVE_TEST_MODEL=f"http://127.0.0.1:{listener.getsockname()[1]}/v1",
        )
        try:
            child = await asyncio.create_subprocess_exec(
                "swift", "test", "--package-path", "macos", cwd=ROOT, env=env
            )
            if code := await child.wait():
                raise SystemExit(code)
            assert [r["enable_thinking"] for r in requests] == [False, False]
            assert len({r["model"] for r in requests}) == 1
            first, second = (r["messages"] for r in requests[:2])
            assert second[: len(first)] == first
            content = [str(message["content"]) for message in second]
            assert sum("[receipt] sent: verified" in line for line in content) == 1
            assert sum("250 ms after input" in line for line in content) == 1
            (screen,) = (line for line in content if line.startswith("[screen]"))
            metadata, guidance = screen.split("\n", 1)
            assert metadata.endswith(" · cursor 10,15")
            assert "open:" in guidance
            assert any(
                line.startswith("[observation]") and line.endswith(" · cursor 20,15")
                for line in content
            )
        finally:
            server.should_exit = True
            await service


if __name__ == "__main__":
    asyncio.run(main())
