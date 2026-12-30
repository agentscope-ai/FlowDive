"""One API process, one authenticated owner. Keep media and jobs out of the prompt."""

import asyncio
import base64
import binascii
import hashlib
import time
from collections import OrderedDict
from dataclasses import dataclass
from io import BytesIO
from uuid import UUID, uuid4

from PIL import Image

from .diagnostics import emit

MODEL = "Qwen4-35B-A3B-FP8"
MAX_IMAGES = 32
MAX_JPEG = 4 << 20
MAX_BODY = 16 << 20
DATA_URL = "data:image/jpeg;base64,"
Scope = tuple[str, str]


class Fault(Exception):
    def __init__(self, code="invalid_request", status=400, **details):
        self.status = status
        self.error = {"code": code, "message": code.replace("_", " "), **details}
        super().__init__(code)


def uid(value):
    try:
        return str(UUID(str(value)))
    except ValueError:
        raise Fault() from None


@dataclass
class Frame:
    width: int
    height: int
    url: str
    media_id: str
    seen: float


def jpeg(data):
    if not data or len(data) > MAX_JPEG:
        raise Fault("image_too_large", 413)
    try:
        with Image.open(BytesIO(data), formats=["JPEG"]) as image:
            if image.width * image.height > 8_388_608:
                raise Fault("image_too_large", 413)
            image.load()
            return image.size
    except (OSError, Image.DecompressionBombError, ValueError):
        raise Fault("unsupported_media", 415) from None


@dataclass
class Job:
    scope: Scope
    rid: str
    engine_id: str
    observe: bool
    state: str = "running"
    task: asyncio.Task | None = None
    ended: float = 0.0


class Registry:
    def __init__(self):
        self.frames = OrderedDict()
        self.jobs = {}
        self.closed = {}
        self.digests = {}
        self.scopes = {}

    def collect(self):
        now = time.monotonic()
        for key, frame in list(self.frames.items()):
            if now - frame.seen > 300:
                del self.frames[key]
                emit(
                    "frame.evicted",
                    level="debug",
                    owner=key[0],
                    frame=key[1],
                    reason="expired",
                )
        for key, job in list(self.jobs.items()):
            if job.ended and now - job.ended > 600:
                del self.jobs[key]
        active = {job.scope for job in self.jobs.values() if not job.ended}
        for scope, stamp in list(self.scopes.items()):
            if now - stamp > 3600 and scope not in active:
                self.close(scope)
                emit("scope.expired", owner=scope)
        for key, stamp in list(self.closed.items()):
            if now - stamp > 86400:
                del self.closed[key]

    def check(self, scope):
        if scope in self.closed:
            raise Fault("scope_closed", 410)

    def begin(self, scope, rid, observe):
        self.collect()
        self.check(scope)
        if rid in self.jobs:
            raise Fault("duplicate_request", 409)
        self.scopes[scope] = time.monotonic()
        if observe and any(
            j.observe and not j.ended and j.scope[0] == scope[0]
            for j in self.jobs.values()
        ):
            raise Fault("observe_busy", 429)
        job = Job(
            scope, rid, ("observe-" if observe else "chatcmpl-") + str(uuid4()), observe
        )
        self.jobs[rid] = job
        return job

    def finish(self, job):
        job.state = "cancelled" if job.state.startswith("cancel") else "finished"
        job.task = None
        job.ended = time.monotonic()

    def close(self, scope):
        self.scopes.pop(scope, None)
        self.closed[scope] = time.monotonic()
        for key in list(self.digests):
            if key[0] == scope:
                del self.digests[key]
                self.frames.pop(key, None)
        return [j for j in self.jobs.values() if j.scope == scope and not j.ended]

    def frame(self, scope, fid, data=None):
        self.check(scope)
        key = (scope, uid(fid))
        frame = self.frames.get(key)
        reused = frame is not None
        if data is not None:
            digest = hashlib.sha256(data).digest()
            if self.digests.get(key, digest) != digest:
                raise Fault("frame_conflict", 409)
            if frame is None:
                width, height = jpeg(data)
                if len(self.digests) >= 65536 and key not in self.digests:
                    raise Fault("scope_capacity", 429)
                self.digests[key] = digest
                frame = Frame(
                    width,
                    height,
                    DATA_URL + base64.b64encode(data).decode(),
                    str(uuid4()),
                    time.monotonic(),
                )
                self.frames[key] = frame
                while (
                    len(self.frames) > 128
                    or sum(len(f.url) for f in self.frames.values()) > 64 << 20
                ):
                    oldest, _ = self.frames.popitem(last=False)
                    emit(
                        "frame.evicted",
                        level="debug",
                        owner=oldest[0],
                        frame=oldest[1],
                        reason="capacity",
                    )
        if frame is None:
            emit("frame.missing", level="debug", owner=scope, frame=key[1])
            raise Fault("frame_missing", 409, missing_frame_ids=[fid])
        frame.seen = time.monotonic()
        self.frames.move_to_end(key)
        return frame, reused

    def messages(self, scope, messages, *, reserve_images=0):
        if not isinstance(messages, list) or not messages:
            raise Fault()
        result = []
        images = reserve_images
        for message in messages:
            if not isinstance(message, dict) or set(message) != {"role", "content"}:
                raise Fault()
            role, content = message["role"], message["content"]
            if role not in ("system", "user", "assistant"):
                raise Fault()
            if isinstance(content, str):
                result.append(message)
                continue
            if not isinstance(content, list) or not content:
                raise Fault()
            blocks = []
            for part in content:
                if not isinstance(part, dict):
                    raise Fault()
                if part.get("type") == "text" and isinstance(part.get("text"), str):
                    blocks.append({"type": "text", "text": part["text"]})
                    continue
                if (
                    part.get("type") != "image_url"
                    or role != "user"
                    or "image_url" not in part
                ):
                    raise Fault()
                images += 1
                if images > MAX_IMAGES:
                    raise Fault("context_limit", 422)
                inline = part["image_url"]
                data = None
                if inline is not None:
                    url = inline.get("url") if isinstance(inline, dict) else None
                    if not isinstance(url, str) or not url.startswith(DATA_URL):
                        raise Fault("unsupported_media", 415)
                    try:
                        data = base64.b64decode(url[len(DATA_URL) :], validate=True)
                    except (binascii.Error, ValueError):
                        raise Fault("unsupported_media", 415) from None
                frame, _ = self.frame(scope, uid(part.get("uuid")), data)
                blocks.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": frame.url},
                        "uuid": frame.media_id,
                    }
                )
            result.append({"role": role, "content": blocks})
        return result
