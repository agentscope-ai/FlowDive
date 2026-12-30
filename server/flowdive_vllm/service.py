"""Per-server request lifetime, streaming and cancellation."""

import asyncio
import json
import time
from contextlib import aclosing

from . import diagnostics
from .diagnostics import StreamStats, emit
from .state import Fault, Registry


async def _drain(operations):
    """Let all cleanup operations finish before reporting a failure."""
    results = await asyncio.gather(*operations, return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            raise result


def sse(payload):
    return "data: " + json.dumps(payload) + "\n\n"


class Service:
    def __init__(self, engine, key):
        if not key:
            raise RuntimeError("Set VLLM_API_KEY")
        self.bearer = ("Bearer " + key).encode()
        self.registry = Registry()
        self.engine = engine
        self._lifecycle = asyncio.Lock()
        self._collector = None
        self.stopped = False

    def _collect(self):
        self._collector = asyncio.get_running_loop().call_later(30, self._collect)
        self.registry.collect()

    async def start(self):
        async with self._lifecycle:
            if self._collector is None:
                self._collect()
                emit("service.started", verbosity=diagnostics.LEVEL)
            self.stopped = False

    async def stop(self):
        async with self._lifecycle:
            self.stopped = True
            if self._collector is not None:
                self._collector.cancel()
                self._collector = None
            emit("service.stopping", scopes=len(self.registry.scopes))
            await _drain(
                self.close_scope(scope) for scope in tuple(self.registry.scopes)
            )
            emit("service.stopped")

    async def close_scope(self, scope):
        jobs = self.registry.close(scope)
        emit("scope.closed", owner=scope, active_jobs=len(jobs))
        try:
            await _drain(self.cancel(job) for job in jobs)
        finally:
            await self.engine.forget(scope)

    async def cancel(self, job):
        if job.state == "running":
            job.state = "cancel_requested"
            emit("job.cancelling", job=job, executing=job.task is not None)
            if job.task:
                job.task.cancel()
                await self.engine.abort(job)
            else:
                # The request may still be reading its body when the scope closes.
                self.registry.finish(job)
        return job.state

    async def stream(self, job, payload):
        started = time.monotonic()
        operation = "observe" if job.observe else "chat"
        stats = None
        failed = False
        try:
            if job.state != "running":
                return
            job.task = asyncio.current_task()
            if job.observe:
                mode, messages, registered = payload
                if registered:
                    yield sse(dict(registered, request_id=job.rid))
                if job.state != "running":
                    return
                counts = await self.engine.observe(job, mode, messages)
                if job.state == "running":
                    emit(
                        "observe.prefilled",
                        job=job,
                        started=started,
                        prefill=mode,
                        prefix_tokens=counts.get("prefix_tokens"),
                        cached_tokens=counts.get("cached_tokens"),
                        vision_source=counts.get("vision_source"),
                    )
                    yield sse(
                        dict(
                            event="completed",
                            request_id=job.rid,
                            prefill=mode,
                            **counts,
                            queue_ms=None,
                            vision_wait_ms=None,
                            elapsed_ms=round((time.monotonic() - started) * 1000, 2),
                        )
                    )
                    if job.state == "running":
                        yield "data: [DONE]\n\n"
            else:
                generator = await self.engine.generate(job, payload)
                if diagnostics.LEVEL != "off":
                    stats = StreamStats(started)
                async with aclosing(generator):
                    async for chunk in generator:
                        if job.state != "running":
                            break
                        if stats is not None:
                            stats.observe(chunk)
                        yield chunk
        except (asyncio.CancelledError, GeneratorExit) as exc:
            if job.state == "running":
                job.state = "cancelled"
                emit("job.disconnected", job=job, exc=exc, started=started)
                await self.engine.abort(job)
                raise
            if isinstance(exc, GeneratorExit):
                raise
        except Exception as exc:
            if job.state != "running":
                return
            failed = True
            error = (
                exc.error
                if isinstance(exc, Fault)
                else Fault("engine_error", 503).error
            )
            emit(
                f"{operation}.failed",
                level="error",
                job=job,
                started=started,
                exc=exc,
                code=error["code"],
            )
            yield sse({"event": "error", "error": dict(error, request_id=job.rid)})
        finally:
            self.registry.finish(job)
            metrics = stats.metrics if stats is not None else {}
            if not failed:
                outcome = job.state
                if outcome == "finished" and (
                    metrics.get("stream_error") or not metrics.get("done", True)
                ):
                    outcome = "incomplete"
                emit(f"{operation}.{outcome}", job=job, started=started, **metrics)
