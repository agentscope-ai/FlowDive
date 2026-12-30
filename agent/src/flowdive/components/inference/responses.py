"""Stream visible text from one Responses API generation. Never replay a desktop request."""

import json
import re
from time import perf_counter
from uuid import uuid4

import httpx
from pydantic import SecretStr, field_validator
from reme_app import Settings, register

from ...diagnostics import elapsed, log
from ...schema import Model
from .base import BaseInference, DeltaHandler, InferenceError


class ResponsesSettings(Settings):
    base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    api_key: SecretStr = SecretStr("")

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        try:
            url = httpx.URL(value)
        except httpx.InvalidURL:
            raise ValueError("Invalid FLOWDIVE_BASE_URL") from None
        if url.scheme not in {"http", "https"} or not url.host or url.userinfo or url.query or url.fragment:
            raise ValueError("FLOWDIVE_BASE_URL must be an HTTP(S) origin and optional API path")
        return value


def is_loopback(url: str) -> bool:
    return httpx.URL(url).host in {"localhost", "127.0.0.1", "::1"}


def _error(data, status: int | None = None) -> InferenceError:
    error = data.get("error", data) if isinstance(data, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    if not isinstance(code, str) or not re.fullmatch("[a-zA-Z0-9_.-]{1,64}", code):
        code = f"http_{status}" if status else "inference_failed"
    return InferenceError(code, status)


@register("responses")
class Responses(BaseInference):
    settings_model = ResponsesSettings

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
        if "Authorization" not in self.client.headers and not is_loopback(self.settings.base_url):
            raise InferenceError("missing_api_key")
        request = str(uuid4())
        payload = {
            "model": model,
            "input": messages,
            "reasoning": {"effort": "high" if review else "none"},
            "max_output_tokens": 4096 if review else 2048,
            "stream": True,
            "store": False,
        }
        if review:
            payload["text"] = {"format": {"type": "json_object"}}
        with log.span(
            "http.responses", level="info", request=request, model=model, mode="slow" if review else "fast"
        ):
            start = perf_counter()
            try:
                async with self.client.stream(
                    "POST", "responses", json=payload, headers={"X-Request-Id": request}
                ) as response:
                    log("http.headers", status=response.status_code, elapsed_ms=elapsed(start))
                    if response.status_code != 200:
                        await response.aread()
                        try:
                            error = response.json()
                        except ValueError:
                            error = None
                        raise _error(error, response.status_code)
                    return await _collect(response, start, None if review else on_delta)
            except httpx.HTTPError:
                raise InferenceError("connection_failed") from None


def _same_id(previous, current):
    if current is None:
        return previous
    if not isinstance(current, str) or not current or (previous is not None and previous != current):
        raise InferenceError("invalid_stream")
    return current


async def _collect(response: httpx.Response, start: float, on_delta: DeltaHandler | None):
    parts = []
    completed = None
    response_id = item_id = final_text = None
    async for line in response.aiter_lines():
        if not line or line.startswith((":", "event:", "id:", "retry:")):
            continue
        if not line.startswith("data:"):
            raise InferenceError("invalid_stream")
        payload = line[5:].strip()
        if payload == "[DONE]":
            if completed is None:
                raise InferenceError("incomplete_stream")
            continue
        try:
            event = json.loads(payload)
        except ValueError:
            raise InferenceError("invalid_stream") from None
        if completed is not None or not isinstance(event, dict):
            raise InferenceError("invalid_stream")
        kind = event.get("type")
        if kind in ("error", "response.failed") or "error" in event:
            raise _error(event.get("response", event))
        if not isinstance(kind, str) or not kind.startswith("response."):
            raise InferenceError("invalid_stream")
        if kind in ("response.incomplete", "response.refusal.delta", "response.refusal.done"):
            raise InferenceError("incomplete_generation")
        snapshot = event.get("response")
        if isinstance(snapshot, dict):
            response_id = _same_id(response_id, snapshot.get("id"))
        if kind in ("response.output_item.added", "response.output_item.done"):
            item = event.get("item")
            if not isinstance(item, dict) or item.get("type") not in ("reasoning", "message"):
                raise InferenceError("invalid_stream")
            if item["type"] == "message":
                item_id = _same_id(item_id, item.get("id"))
        if kind in ("response.output_text.delta", "response.output_text.done"):
            item_id = _same_id(item_id, event.get("item_id"))
            if final_text is not None:
                raise InferenceError("invalid_stream")
        if kind == "response.output_text.done":
            final_text = event.get("text")
            if not isinstance(final_text, str):
                raise InferenceError("invalid_stream")
        elif kind == "response.output_text.delta":
            text = event.get("delta")
            if not isinstance(text, str):
                raise InferenceError("invalid_stream")
            if not parts:
                log("inference.first_token", level="info", elapsed_ms=elapsed(start))
            parts.append(text)
            if on_delta:
                await on_delta(text)
        elif kind == "response.completed":
            completed = snapshot
            if not isinstance(completed, dict) or completed.get("status") != "completed":
                raise InferenceError("incomplete_generation")
    if completed is None:
        raise InferenceError("incomplete_stream")
    if completed.get("error") is not None:
        raise _error(completed)
    if completed.get("incomplete_details") is not None:
        raise InferenceError("incomplete_generation")
    return _result(completed, "".join(parts), item_id, final_text)


def _result(response: dict, streamed: str, item_id: str | None, final_text: str | None) -> tuple[str, int]:
    # The final snapshot must describe exactly one assistant message, never a tool call.
    output = response.get("output")
    if not isinstance(output, list) or not all(isinstance(item, dict) for item in output):
        raise InferenceError("invalid_stream")
    messages = [item for item in output if item.get("type") != "reasoning"]
    if len(messages) != 1:
        raise InferenceError("invalid_stream")
    message = messages[0]
    if message.get("type") != "message" or message.get("role") != "assistant":
        raise InferenceError("invalid_stream")
    _same_id(item_id, message.get("id"))
    match message.get("content"):
        case [{"type": "output_text", "text": str(text)}]:
            if (
                message.get("status", "completed") != "completed"
                or not text
                or (streamed and text != streamed)
                or (final_text is not None and text != final_text)
            ):
                raise InferenceError("incomplete_generation")
        case _:
            raise InferenceError("invalid_stream")

    usage = response.get("usage")
    if not isinstance(usage, dict):
        return text, 0
    inputs = usage.get("input_tokens_details")
    outputs = usage.get("output_tokens_details")
    total = usage.get("total_tokens", 0)
    log(
        "inference.usage",
        total_tokens=total,
        prompt_tokens=usage.get("input_tokens"),
        completion_tokens=usage.get("output_tokens"),
        cached_tokens=inputs.get("cached_tokens") if isinstance(inputs, dict) else None,
        reasoning_tokens=outputs.get("reasoning_tokens") if isinstance(outputs, dict) else None,
    )
    return text, total if type(total) is int and total >= 0 else 0
