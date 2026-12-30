"""Bind once on loopback. Only report readiness after application startup."""

import asyncio
import os
import socket

import uvicorn
from reme_app.services.http import HttpService

from . import FlowDive
from .diagnostics import log


class LocalServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets)
        if self.started:
            port = sockets[0].getsockname()[1]
            log("process.ready", level="info", port=port)
            print("FLOWDIVE_READY", port, flush=True)


async def main():
    if not os.environ.get("FLOWDIVE_TOKEN", "").strip():
        raise SystemExit("FlowDive must be started with a private FLOWDIVE_TOKEN")
    os.umask(0o077)
    parent = os.getppid()
    service = HttpService(FlowDive())
    config = uvicorn.Config(
        service.api,
        log_level="warning",
        access_log=False,
        ws_max_size=6 << 20,
        ws_per_message_deflate=False,
        timeout_graceful_shutdown=3,
    )
    server = LocalServer(config)
    with socket.create_server(("127.0.0.1", 0)) as listener:
        async with asyncio.TaskGroup() as tasks:
            process = tasks.create_task(server.serve(sockets=[listener]))
            while not process.done():
                await asyncio.sleep(0.5)
                if not server.should_exit and os.getppid() != parent:
                    log("process.parent_lost", level="info")
                    server.should_exit = True


if __name__ == "__main__":
    with log.span("process", level="info", parent=os.getppid()):
        asyncio.run(main())
