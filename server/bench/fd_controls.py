"""Controls for one serial, synthetic, prefilled request group. Never serve real traffic."""

from array import array
from functools import wraps
from time import perf_counter_ns as clock


class Controls:
    def __init__(self, mark):
        self.mark = mark
        self.reset()

    def reset(self):
        self.segments = []
        self.reference = None
        self.trial = -1
        self.rendering = False

    def begin(self):
        self.trial += 1
        # Reference, 12 full renders (A/A), then alternating ABBA blocks.
        self.reuse = self.trial >= 13 and (self.trial - 13) % 4 in (1, 2)
        self.calls = self.hits = self.pieces = self.saved = 0
        self.rendering = True

    def encode(self, original, owner, text, allow_special):
        if not self.rendering:
            return original(owner, text, allow_special=allow_special)
        pos = self.calls
        self.calls += 1
        if self.reuse and pos < len(self.segments):
            tokenizer, literal, mode, ids = self.segments[pos]
            if owner is tokenizer and literal == text and mode == allow_special:
                self.hits += 1
                self.saved += len(ids)
                self.pieces += len(ids)
                return ids.copy()
        ids = original(owner, text, allow_special=allow_special)
        self.pieces += len(ids)
        if self.trial == 0:
            self.segments.append((owner, text, allow_special, ids.copy()))
        return ids

    def verify(self, request):
        start = clock()
        params = request.sampling_params
        if params.temperature != 0 or params.sampling_type.name != "GREEDY":
            raise ValueError("Expected greedy sampling")
        media = tuple(
            (m.identifier, m.mm_position.offset, m.mm_position.length)
            for m in request.mm_features or ()
        )
        key = (array("I", request.prompt_token_ids), media, params.max_tokens)
        if self.trial == 0:
            self.reference = key
        elif self.reference != key:
            raise ValueError("Engine input changed in fixed replay")
        self.mark("checked", start, clock(), len(media))
        for name, value in (
            ("trial", self.trial),
            ("segments", self.calls),
            ("piece_tokens", self.pieces),
            ("hits", self.hits),
            ("saved_tokens", self.saved),
        ):
            now = clock()
            self.mark(name, now, now, value)

    def install(self, chat, tokenizer, core):
        cls = type(tokenizer)
        original = cls.tokenize_segment
        render = chat.render_chat_request
        send = core.add_request_async

        @wraps(original)
        def encode(owner, text, *, allow_special=False):
            return self.encode(original, owner, text, allow_special)

        @wraps(render)
        async def wrapped(request, *a, **kw):
            if not request.add_generation_prompt:
                self.reset()
                return await render(request, *a, **kw)
            self.begin()
            try:
                return await render(request, *a, **kw)
            finally:
                self.rendering = False

        @wraps(send)
        async def submit(request, *a, **kw):
            if self.trial >= 0:
                self.verify(request)
            return await send(request, *a, **kw)

        cls.tokenize_segment = encode
        chat.render_chat_request = wrapped
        core.add_request_async = submit
