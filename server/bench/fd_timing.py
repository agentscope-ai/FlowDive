"""Isolated, serial, single-H20 telemetry for the locked FlowDive runtime."""

import inspect
import os
from collections import deque
from functools import wraps
from time import perf_counter_ns as clock

from flowdive_vllm.worker import VisionWorker


def mark(label, begin, end, device_us=-1):
    # Linux perf_counter is shared across local processes. No request data is logged.
    with open(os.environ["FD_BENCH_TRACE"], "a", encoding="ascii") as trace:
        trace.write(f"{label},{begin},{end},{device_us}\n")


def span(target, attr, label):
    original = getattr(target, attr)

    @wraps(original)
    def sync(*args, **kwargs):
        start = clock()
        result = original(*args, **kwargs)
        mark(label, start, clock())
        return result

    @wraps(original)
    async def asynchronous(*args, **kwargs):
        start = clock()
        result = await original(*args, **kwargs)
        mark(label, start, clock())
        return result

    setattr(
        target, attr, asynchronous if inspect.iscoroutinefunction(original) else sync
    )


class SegmentTrial:
    """One synthetic history at a time. Alternate original and memoized segments."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.saved = self.reference = None
        self.index = -1
        self.active = False

    def encode(self, original, tokenizer, text, *, allow_special=False):
        if len(text) < 1024 or self.index < 0:
            return original(tokenizer, text, allow_special=allow_special)
        if self.active and self.saved is not None:
            owner, literal, mode, ids = self.saved
            if owner is tokenizer and mode == allow_special and text == literal:
                self.hits += 1
                return ids.copy()
        ids = original(tokenizer, text, allow_special=allow_special)
        if self.index == 0:
            self.saved = tokenizer, text, allow_special, ids.copy()
        return ids

    def install(self, chat, tokenizer):
        render = chat.render_chat_request
        cls = type(tokenizer)
        original = cls.tokenize_segment

        @wraps(original)
        def encode(owner, text, *, allow_special=False):
            return self.encode(original, owner, text, allow_special=allow_special)

        @wraps(render)
        async def paired(request, *a, **kw):
            if not request.add_generation_prompt:
                self.reset()
                return await render(request, *a, **kw)
            self.index += 1
            # Two verification requests, then ABBA cycles to balance drift.
            self.active = self.index == 1 or (
                self.index >= 2 and (self.index - 2) % 4 in (1, 2)
            )
            self.hits = 0
            result = await render(request, *a, **kw)
            stamp = clock()
            mark("hit" if self.hits else "full", stamp, stamp)
            if self.index in (0, 1):
                prompt = result[1][0]
                fields = ("prompt_token_ids", "mm_hashes", "mm_placeholders")
                snapshot = tuple(prompt.get(field) for field in fields)
                if not snapshot[0]:
                    raise ValueError("Expected prompt tokens")
                if self.index == 0:
                    from copy import deepcopy

                    self.reference = deepcopy(snapshot)
                elif self.reference != snapshot:
                    raise ValueError("Mismatched engine inputs")
                else:
                    self.reference = None
                    mark("verified", stamp, clock())
            return result

        cls.tokenize_segment = encode
        chat.render_chat_request = paired


class Timing:
    name = "flowdive_timing"
    required_tasks = ("generate",)

    def attach_router(self, app):
        pass

    async def init_state(self, engine_client, state, args):
        from starlette.requests import Request

        chat = state.openai_serving_chat
        renderer = chat.renderer
        span(Request, "body", "body")
        span(Request, "json", "json")
        span(chat, "render_chat_request", "render")
        span(renderer, "render_messages_async", "template")
        span(renderer, "tokenize_prompts_async", "tokenize")
        span(renderer, "process_for_engine_async", "prepare")
        tokenizer = renderer.get_tokenizer()
        if os.getenv("FD_BENCH_CONTROLS") == "1":
            from fd_controls import Controls

            Controls(mark).install(chat, tokenizer, engine_client.engine_core)
        elif os.getenv("FD_BENCH_PAIRS") == "1":
            SegmentTrial().install(chat, tokenizer)
        for name in ("_encode_chat_segments", "apply_chat_template", "encode"):
            if hasattr(tokenizer, name):
                span(type(tokenizer), name, name.lstrip("_"))
        span(engine_client, "add_request", "submit")
        span(engine_client.engine_core, "add_request_async", "send_core")
        generate = engine_client.generate

        @wraps(generate)
        async def first_output(*a, **kw):
            begin = clock()
            stream = generate(*a, **kw)
            first = True
            try:
                async for output in stream:
                    if first:
                        mark("first_output", begin, clock())
                        first = False
                    yield output
            finally:
                await stream.aclose()

        engine_client.generate = first_output


class TimingWorker(VisionWorker):
    def init_worker_extension(self):
        import torch
        from vllm.v1.core.kv_cache_manager import KVCacheManager
        from vllm.v1.engine.core import EngineCore
        from vllm.v1.request import Request
        from vllm.v1.worker.gpu.model_runner import GPUModelRunner

        span(EngineCore, "preprocess_add_request", "core_input")
        span(Request, "update_block_hashes", "hash")
        span(KVCacheManager, "get_computed_blocks", "lookup")
        original = GPUModelRunner.execute_model
        pending = deque()

        @wraps(original)
        def execute(runner, *a, **kw):
            # Read completed events on a subsequent step without stalling this one.
            while pending and pending[0][3].query():
                start, end, before, after = pending.popleft()
                mark("device", start, end, round(before.elapsed_time(after) * 1000))
            before = torch.cuda.Event(enable_timing=True)
            after = torch.cuda.Event(enable_timing=True)
            start = clock()
            before.record()
            output = original(runner, *a, **kw)
            after.record()
            end = clock()
            pending.append((start, end, before, after))
            mark("launch", start, end)
            return output

        GPUModelRunner.execute_model = execute
