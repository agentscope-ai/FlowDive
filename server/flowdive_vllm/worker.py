"""Single-GPU extension for the pinned vLLM V1 model runner."""

import logging
import time
from collections import OrderedDict

from . import diagnostics
from .diagnostics import emit

__all__ = ["VisionWorker"]

log = logging.getLogger("vllm.flowdive")


class WarmImages:
    """Transfer a prepared tensor only when the normal scheduler owns its slot."""

    def __init__(self, runner):
        self.items = OrderedDict()
        self.runner = runner
        self.original = runner.prepare_mm_inputs
        runner.prepare_mm_inputs = self.prepare

    def expire(self, scope=None):
        for key, (owner, deadline, _) in list(self.items.items()):
            if owner == scope or time.monotonic() >= deadline:
                del self.items[key]
                emit(
                    "vision.evicted",
                    owner=owner,
                    level="debug",
                    reason="released" if owner == scope else "expired",
                )

    def prepare(self, scheduled):
        self.expire()
        cache = self.runner.encoder_cache
        for request_id, indexes in scheduled.items():
            for index in indexes:
                feature = cache.mm_features[request_id][index]
                entry = self.items.pop(feature.identifier, None)
                if entry is not None:
                    cache.encoder_outputs.setdefault(feature.identifier, entry[2])
                    if diagnostics.LEVEL != "off":
                        emit("vision.reused", owner=entry[0], remaining=len(self.items))
                        log.info("FlowDive reused preencoded vision features")
        return self.original(scheduled)


class VisionWorker:
    def fd_forget(self, scope):
        if warm := getattr(self, "_fd_warm", None):
            warm.expire(scope)

    def fd_encode(self, scope, key, buffers, request):
        import torch
        from vllm.multimodal.inputs import MultiModalKwargsItem
        from vllm.v1.serial_utils import MsgpackDecoder

        started = time.monotonic()
        runner = self.model_runner.model_state.encoder_runner
        if not hasattr(self, "_fd_warm"):
            self._fd_warm = WarmImages(runner)
        warm = self._fd_warm
        warm.expire()
        if key in warm.items or key in runner.encoder_cache.encoder_outputs:
            emit("vision.ready", owner=scope, request=request, started=started)
            return "ready"
        item = MsgpackDecoder(MultiModalKwargsItem).decode(
            [bytearray(b) for b in buffers]
        )
        with torch.inference_mode():
            (output,) = runner.execute_mm_encoder([("image", item)])
            if output.nbytes > 64 << 20:
                raise ValueError("Image features exceed the speculative memory budget")
            # CUDA graph buffers may be overwritten by the next encoder run.
            tensor = output.clone()
            torch.cuda.current_stream().synchronize()
        warm.items[key] = (scope, time.monotonic() + 30, tensor)
        while len(warm.items) > 2:
            _, evicted = warm.items.popitem(last=False)
            emit("vision.evicted", owner=evicted[0], level="debug", reason="capacity")
        emit(
            "vision.encoded",
            owner=scope,
            request=request,
            started=started,
            features_bytes=output.nbytes,
            pending=len(warm.items),
        )
        return "computed"
