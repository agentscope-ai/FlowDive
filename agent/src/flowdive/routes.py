"""The router authenticates the native client before calling this handler."""

import asyncio

from starlette.websockets import WebSocketDisconnect

from .audio import Microphone
from .diagnostics import log
from .schema import AudioControl, incoming


async def serve(app, socket):
    with log.span("ws", level="info"):
        controller = await app.component("foreground")
        channel = Channel(app, socket, await app.component("speech"))
        try:
            await controller.connect(channel)
        except WebSocketDisconnect as exc:
            log("ws.disconnect", level="info", code=exc.code)
        finally:
            await channel.mic.stop()


def _record(direction, kind, fields):
    if not log.debug:
        return
    log(
        direction,
        kind=kind,
        session=fields.get("session"),
        turn=fields.get("turn"),
        request=fields.get("request") or fields.get("id"),
        frame=fields.get("frame"),
        task=fields.get("task"),
        state=fields.get("state"),
        background=fields.get("background"),
        width=fields.get("width"),
        height=fields.get("height"),
        outcome=fields.get("outcome"),
        after_ms=fields.get("after_ms"),
        chars=len(fields.get("text") or ""),
    )


class Channel:
    def __init__(self, app, socket, speech):
        self.app = app
        self.socket = socket
        self.lock = asyncio.Lock()
        self.mic = Microphone(speech, self, app.config.language)

    async def accept(self):
        await self.socket.accept()
        log("ws.accept")

    async def close(self):
        log("ws.reject", level="info", code=1008)
        await self.socket.close(1008)

    async def send(self, type: str, **payload):
        async with self.lock:
            await self.socket.send_json({"type": type, **payload})
            _record("ws.send", type, payload)

    async def __aiter__(self):
        while True:
            packet = await self.socket.receive()
            if packet["type"] == "websocket.disconnect":
                return
            try:
                if packet.get("bytes") is not None:
                    await self.mic.feed(packet["bytes"])
                    continue
                event = incoming.validate_json(packet["text"])
            except ValueError:
                log("ws.invalid", level="error")
                await self.close()
                return
            _record("ws.receive", event.type, vars(event))
            if isinstance(event, AudioControl):
                if event.type == "listen":
                    await self.mic.listen(event.stream)
                else:
                    await self.mic.stop(event.stream)
            elif event.type == "history":
                reply = await self.app.call("history")
                await self.send("history", sessions=reply.answer)
            else:
                if event.type in {"open", "new"}:
                    await self.mic.stop()
                yield event
