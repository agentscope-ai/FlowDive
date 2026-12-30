"""DashScope chat completions. Never expose model reasoning to the action parser or TTS."""

import json
import re
from collections.abc import AsyncIterator
from time import perf_counter
from uuid import uuid4

import httpx
from pydantic import SecretStr
from reme_app import Settings, register

from ...diagnostics import elapsed, log
from ...schema import Model
from .base import BaseInference, DeltaHandler, InferenceError


class BailianSettings(Settings):
    base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    api_key: SecretStr = SecretStr("")


def _error(data, status: int | None = None) -> InferenceError:
    error = data.get("error") if isinstance(data, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    if not isinstance(code, str) or not re.fullmatch("[a-zA-Z0-9_.-]{1,64}", code):
        code = f"http_{status}" if status else "inference_failed"
    return InferenceError(code, status)


async def _events(response: httpx.Response, request_id: str) -> AsyncIterator[dict]:
    if response.status_code != 200:
        await response.aread()
        try:
            data = response.json()
        except ValueError:
            data = None
        raise _error(data, response.status_code)

    done = False
    async for line in response.aiter_lines():
        if not line or line.startswith(":"):
            continue
        if done or not line.startswith("data:"):
            raise InferenceError("invalid_stream")
        payload = line[5:].strip()
        if payload == "[DONE]":
            # Drain to HTTP EOF so the connection can be reused.
            done = True
            continue
        try:
            event = json.loads(payload)
        except ValueError:
            raise InferenceError("invalid_stream") from None
        if not isinstance(event, dict):
            raise InferenceError("invalid_stream")
        if event.get("request_id", request_id) != request_id:
            raise InferenceError("unexpected_request")
        if "error" in event or event.get("event") == "error":
            raise _error(event)
        yield event
    if not done:
        raise InferenceError("incomplete_stream")


@register("bailian")
class Bailian(BaseInference):
    settings_model = BailianSettings

    async def _start(self):
        key = self.settings.api_key.get_secret_value().strip()
        self.client = httpx.AsyncClient(
            base_url=self.settings.base_url,
            headers={"Authorization": f"Bearer {key}"} if key else {},
            timeout=httpx.Timeout(60, connect=8),
            trust_env=False,
        )
        log("inference.ready", level="info", configured=bool(key))

    async def _close(self):
        await self.client.aclose()

    async def generate(
        self,
        model: Model,
        messages: list[dict],
        *,
        review: bool = False,
        on_delta: DeltaHandler | None = None,
    ) -> tuple[str, int]:
        if "Authorization" not in self.client.headers:
            raise InferenceError("missing_api_key")
        request = str(uuid4())
        payload = {
            "model": model,
            "messages": messages,
            "enable_thinking": review,
            "temperature": 0.2 if review else 0.1,
            "max_tokens": 4096 if review else 2048,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if review:
            payload["response_format"] = {"type": "json_object"}
        headers = {"X-Request-Id": request}
        with log.span(
            "http.chat", level="info", request=request, model=model, mode="slow" if review else "fast"
        ):
            start = perf_counter()
            try:
                async with self.client.stream(
                    "POST", "chat/completions", json=payload, headers=headers
                ) as response:
                    log("http.headers", status=response.status_code, elapsed_ms=elapsed(start))
                    return await _collect(_events(response, request), start, None if review else on_delta)
            except httpx.HTTPError:
                raise InferenceError("connection_failed") from None


async def _collect(events, start, on_delta):
    parts, total, finished = [], 0, False
    async for event in events:
        usage = event.get("usage")
        if isinstance(usage, dict):
            tokens = usage.get("total_tokens")
            if type(tokens) is int and tokens >= 0:
                total = tokens
            details = usage.get("prompt_tokens_details") or {}
            completion = usage.get("completion_tokens_details") or {}
            log(
                "inference.usage",
                level="info",
                total_tokens=total,
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
                cached_tokens=details.get("cached_tokens"),
                reasoning_tokens=completion.get("reasoning_tokens"),
            )
        choices = event.get("choices")
        if choices == [] and usage:
            continue
        if not isinstance(choices, list) or len(choices) != 1 or finished:
            raise InferenceError("invalid_stream")
        choice = choices[0]
        if not isinstance(choice, dict) or choice.get("index", 0) != 0:
            raise InferenceError("invalid_stream")
        delta = choice.get("delta")
        if not isinstance(delta, dict) or delta.get("tool_calls") or delta.get("function_call"):
            raise InferenceError("invalid_stream")
        content = delta.get("content")
        if content is not None and not isinstance(content, str):
            raise InferenceError("invalid_stream")
        if content:
            if not parts:
                log("inference.first_token", level="info", elapsed_ms=elapsed(start))
            parts.append(content)
        reason = choice.get("finish_reason")
        if reason is not None:
            if reason != "stop":
                raise InferenceError("incomplete_generation")
            finished = True
        if content and on_delta:
            await on_delta(content)
    if not finished or not parts:
        raise InferenceError("incomplete_generation")
    return "".join(parts), total
