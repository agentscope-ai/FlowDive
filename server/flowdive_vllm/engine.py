"""Version-sensitive vLLM calls live here and in worker.py."""

import time

from .diagnostics import emit
from .state import MODEL, Fault


def image_cut(prompt, end_id):
    positions = prompt.get("mm_placeholders", {}).get("image", [])
    if not positions:
        raise Fault("invalid_cut", 422)
    last = positions[-1]
    end = last.offset + last.length
    ids = prompt["prompt_token_ids"]
    # Some processors include vision_end in the span, others place it just after.
    if end < len(ids) and ids[end] == end_id:
        end += 1
    if not 0 < end <= len(ids) or ids[end - 1] != end_id:
        raise Fault("invalid_cut", 422)
    return ids[:end]


class Engine:
    def __init__(self, client, chat):
        self.client = client
        self.chat = chat

    async def abort(self, job):
        started = time.monotonic()
        await self.client.abort(job.engine_id)
        emit("engine.aborted", job=job, started=started, level="debug")

    async def forget(self, scope):
        await self.client.collective_rpc("fd_forget", args=("/".join(scope),))

    async def generate(self, job, body):
        from vllm.entrypoints.openai.chat_completion.protocol import (
            ChatCompletionRequest,
        )
        from vllm.entrypoints.serve.engine.protocol import ErrorResponse

        request = ChatCompletionRequest(
            **body, request_id=job.engine_id.removeprefix("chatcmpl-")
        )
        started = time.monotonic()
        result = await self.chat.create_chat_completion(request)
        if isinstance(result, ErrorResponse):
            raise Fault("generation_rejected", result.error.code)
        emit("chat.stream_opened", job=job, started=started, level="debug")
        return result

    async def observe(self, job, mode, messages):
        from vllm import SamplingParams
        from vllm.entrypoints.openai.chat_completion.protocol import (
            ChatCompletionRequest,
        )
        from vllm.v1.serial_utils import MsgpackEncoder

        vision = mode == "none"
        req = ChatCompletionRequest(
            model=MODEL,
            messages=messages,
            reasoning_effort="none",
            add_generation_prompt=False,
            max_tokens=1,
            temperature=0,
        )
        started = time.monotonic()
        rendered = await self.chat.render_chat_request(req, skip_mm_cache=vision)
        if not isinstance(rendered, tuple) or len(rendered[1]) != 1:
            raise Fault("render_failed", 422)
        prompt = rendered[1][0]
        emit("observe.rendered", level="debug", job=job, prefill=mode, started=started)
        if vision:
            key = prompt["mm_hashes"]["image"][-1]
            item = prompt["mm_kwargs"]["image"][-1]
            if item is None:
                raise Fault("vision_input_missing", 503)
            buffers = [bytes(buf) for buf in MsgpackEncoder().encode(item)]
            (source,) = await self.client.collective_rpc(
                "fd_encode", args=("/".join(job.scope), key, buffers, job.rid)
            )
            return dict(prefix_tokens=None, cached_tokens=None, vision_source=source)
        if mode == "image_end":
            end_id = self.client.model_config.hf_config.vision_end_token_id
            prompt["prompt_token_ids"] = image_cut(prompt, end_id)
        params = SamplingParams(max_tokens=1, temperature=0, detokenize=False)
        last = None
        started = time.monotonic()
        async for output in self.client.generate(prompt, params, job.engine_id):
            last = output
        if last is None or not last.finished:
            raise Fault("prefill_failed", 503)
        emit("engine.prefilled", job=job, started=started, level="debug", prefill=mode)
        return dict(
            prefix_tokens=len(prompt["prompt_token_ids"]),
            cached_tokens=last.num_cached_tokens,
            vision_source="none" if mode == "history_end" else None,
        )
