"""FlowDive endpoint plugin. Other OpenAI clients stay on vLLM's own routes."""

import hmac
import os
import time
from importlib.metadata import entry_points, version
from typing import Literal

from fastapi import Request
from pydantic import BaseModel, ConfigDict, ValidationError
from starlette.responses import JSONResponse, Response, StreamingResponse

from .diagnostics import emit
from .engine import Engine
from .service import Service
from .state import MAX_BODY, MODEL, Fault, uid

__all__ = ["FlowDivePlugin", "check_version"]

VLLM_BASE = "0.36.0rc1.dev694+g63e71198a"


def check_version():
    if version("vllm") != VLLM_BASE:
        raise RuntimeError(f"Expected vllm=={VLLM_BASE}. See the upgrade checklist.")
    plugins = entry_points(group="vllm.endpoint_plugins", name="flowdive")
    if len(plugins) != 1 or next(iter(plugins)).load() is not FlowDivePlugin:
        raise RuntimeError("Install exactly one flowdive-vllm wheel")


class Meta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: Literal["Qwen4-35B-A3B-FP8"]
    prefill: Literal["none", "image_end", "history_end"]
    frame_id: str | None = None
    reason: Literal["speech", "idle", "compact", "resume"] = "idle"
    reasoning_effort: Literal["none"] | None = None
    messages: list[dict] | None = None


def failure(error, request, operation, started, scope=None, rid=None):
    emit(
        f"{operation}.rejected",
        level="error",
        owner=scope,
        request=rid,
        started=started,
        status=error.status,
        code=error.error["code"],
    )
    info = dict(error.error)
    if rid := request.headers.get("x-request-id"):
        info["request_id"] = rid
    return JSONResponse({"error": info}, status_code=error.status)


def authorize(request):
    service = request.app.state.flowdive
    auth = request.headers.get("authorization", "")
    if not hmac.compare_digest(auth.encode(), service.bearer):
        raise Fault("unauthorized", 401)
    if service.stopped:
        raise Fault("service_unavailable", 503)
    headers = request.headers
    scope = uid(headers.get("x-fd-session")), uid(headers.get("x-fd-scope"))
    if request.method == "POST":
        size = headers.get("content-length", "")
        if not size.isdecimal() or int(size) > MAX_BODY:
            raise Fault("body_too_large", 413)
    return service, scope


async def read_observe(request, service, scope):
    if not request.headers.get("content-type", "").startswith("multipart/form-data;"):
        raise Fault("unsupported_media", 415)
    async with request.form(max_files=2, max_fields=1, max_part_size=MAX_BODY) as form:
        if len(form.multi_items()) != len(form) or set(form) - {"meta", "frame"}:
            raise Fault()
        raw = form.get("meta")
        if not isinstance(raw, str):
            if not raw or raw.content_type != "application/json":
                raise Fault()
            raw = await raw.read()
        meta = Meta.model_validate_json(raw)
        upload = form.get("frame")
        if upload is not None and getattr(upload, "content_type", "") != "image/jpeg":
            raise Fault("unsupported_media", 415)
        data = await upload.read() if upload else None
    history = meta.prefill == "history_end"
    vision = meta.prefill == "none"
    if history and (meta.frame_id is not None or data is not None):
        raise Fault()
    if vision:
        if (
            data is None
            or meta.messages is not None
            or meta.reasoning_effort is not None
        ):
            raise Fault()
        messages = []
    else:
        if (
            not meta.messages
            or meta.messages[0].get("role") != "system"
            or meta.reasoning_effort != "none"
        ):
            raise Fault()
        messages = service.registry.messages(
            scope, meta.messages, reserve_images=0 if history else 1
        )
    registered = None
    if not history:
        fid = uid(meta.frame_id)
        frame, reused = service.registry.frame(scope, fid, data)
        registered = dict(
            event="frame_registered",
            frame_id=fid,
            width=frame.width,
            height=frame.height,
            reused=reused,
        )
        messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "uuid": frame.media_id,
                        "image_url": {"url": frame.url},
                    }
                ],
            }
        )
    return meta.prefill, messages, registered


def chat_body(registry, scope, body):
    if not isinstance(body, dict) or set(body) - {
        "model",
        "messages",
        "reasoning_effort",
        "temperature",
        "max_tokens",
        "stream",
        "stream_options",
        "n",
    }:
        raise Fault()
    if (
        body.get("model") != MODEL
        or body.get("reasoning_effort") != "none"
        or body.get("stream") is not True
        or body.get("stream_options") != {"include_usage": True}
        or body.get("n", 1) != 1
        or type(body.get("max_tokens")) is not int
        or not 0 < body["max_tokens"] <= 4096
    ):
        raise Fault()
    body["messages"] = registry.messages(scope, body.get("messages"))
    return body


async def submit(request, observe):
    operation = "observe" if observe else "chat"
    started = time.monotonic()
    scope = rid = job = None
    try:
        service, scope = authorize(request)
        rid = uid(request.headers.get("x-request-id"))
        job = service.registry.begin(scope, rid, observe)
        emit(
            f"{operation}.received",
            job=job,
            level="debug",
            body_bytes=int(request.headers["content-length"]),
        )
        if observe:
            payload = await read_observe(request, service, scope)
        else:
            payload = chat_body(service.registry, scope, await request.json())
        service.registry.check(scope)
        if observe:
            mode, messages, frame = payload
            emit(
                "observe.accepted",
                job=job,
                started=started,
                prefill=mode,
                messages=len(messages),
                frame=frame and frame["frame_id"],
                reused=frame and frame["reused"],
                width=frame and frame["width"],
                height=frame and frame["height"],
            )
        else:
            emit(
                "chat.accepted",
                job=job,
                started=started,
                messages=len(payload["messages"]),
                max_tokens=payload["max_tokens"],
            )
        return StreamingResponse(
            service.stream(job, payload), media_type="text/event-stream"
        )
    except (ValidationError, ValueError, Fault) as exc:
        if job:
            service.registry.finish(job)
        return failure(
            exc if isinstance(exc, Fault) else Fault(),
            request,
            operation,
            started,
            scope,
            rid,
        )
    except BaseException as exc:
        emit(
            f"{operation}.failed",
            level="error",
            owner=scope,
            request=rid,
            started=started,
            exc=exc,
        )
        if job:
            service.registry.finish(job)
        raise


class ChatMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] == "http"
            and scope["method"] == "POST"
            and scope["path"] == "/v1/chat/completions"
            and any(k in (b"x-fd-session", b"x-fd-scope") for k, _ in scope["headers"])
        ):
            response = await submit(Request(scope, receive), False)
            await response(scope, receive, send)
        else:
            await self.app(scope, receive, send)


class FlowDivePlugin:
    name = "flowdive"
    required_tasks = ("generate",)

    def attach_router(self, app):
        app.add_middleware(ChatMiddleware)

        @app.post("/observe")
        async def observe(request: Request):
            return await submit(request, True)

        @app.delete("/requests/{request_id}")
        async def cancel(request: Request, request_id: str):
            started = time.monotonic()
            scope = rid = None
            try:
                service, scope = authorize(request)
                rid = uid(request_id)
                job = service.registry.jobs.get(rid)
                if not job or job.scope != scope:
                    raise Fault("unknown_request", 404)
                state = await service.cancel(job)
                status = 202 if state == "cancel_requested" else 200
                emit(
                    "abort.completed",
                    job=job,
                    state=state,
                    status=status,
                    started=started,
                )
                return JSONResponse(
                    {"request_id": job.rid, "state": state},
                    status_code=status,
                )
            except Fault as exc:
                return failure(exc, request, "abort", started, scope, rid)
            except BaseException as exc:
                emit(
                    "abort.failed",
                    level="error",
                    owner=scope,
                    request=rid,
                    started=started,
                    exc=exc,
                )
                raise

        @app.delete("/scopes/{scope_id}")
        async def close(request: Request, scope_id: str):
            started = time.monotonic()
            scope = None
            try:
                service, scope = authorize(request)
                if uid(scope_id) != scope[1]:
                    raise Fault("forbidden", 403)
                await service.close_scope(scope)
                emit("release.completed", owner=scope, started=started, status=204)
                return Response(status_code=204)
            except Fault as exc:
                return failure(exc, request, "release", started, scope)
            except BaseException as exc:
                emit(
                    "release.failed",
                    level="error",
                    owner=scope,
                    started=started,
                    exc=exc,
                )
                raise

    async def init_state(self, engine_client, state, args):
        check_version()
        if args.api_key or engine_client is None:
            raise RuntimeError("Use a single VLLM_API_KEY and a live engine")
        if hasattr(state, "flowdive"):
            raise RuntimeError("FlowDive is already initialized")
        state.flowdive = Service(
            Engine(engine_client, state.openai_serving_chat), os.getenv("VLLM_API_KEY")
        )

    async def start(self, state):
        await state.flowdive.start()

    async def stop(self, state):
        # A failed init_state has nothing to tear down.
        if hasattr(state, "flowdive"):
            await state.flowdive.stop()
