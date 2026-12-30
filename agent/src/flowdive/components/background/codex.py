"""Local Codex scheduling. Terminal results only escape after wrapper cleanup."""

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from pydantic import Field
from reme_app import FlowError, Ref, Settings, register
from reme_app.components.agent_wrapper import BaseAgentWrapper

from ...diagnostics import log
from ...schema import Manage, Model, configured_model
from .base import BaseBackground
from .compact import candidate
from .delegate import deliver, revise
from .intent import explicit_target


class BackgroundSettings(Settings):
    concurrency: int = Field(default=10, ge=1, le=10)


@dataclass(eq=False)
class _Execution:
    session: str
    task: str
    hint: str
    directory: Path
    user_text: str
    compact: bool
    owner: asyncio.Task
    edits_closed: asyncio.Event
    revision: int = 1
    status: str = "queued"
    grant: str = ""
    worker: asyncio.Task = field(init=False)
    observed: dict[str, str] = field(default_factory=dict)

    @property
    def stopping(self) -> bool:
        return bool(self.owner.cancelling() or self.worker.cancelling())


@register("codex_background")
class CodexBackground(BaseBackground):
    settings_model = BackgroundSettings
    delegate = Ref(BaseAgentWrapper)
    compact = Ref(BaseAgentWrapper)

    def _init(self) -> None:
        self._active: dict[tuple[str, str], _Execution] = {}
        self._delegates = asyncio.Semaphore(self.settings.concurrency)
        self._summaries = asyncio.Semaphore(1)

    async def _close(self) -> None:
        owners = [job.owner for job in self._active.values()]
        for task in owners:
            if not task.cancelling():
                task.cancel()
        await asyncio.gather(*owners, return_exceptions=True)

    def cancel(self, session: str, task: str) -> bool:
        job = self._active.get((session, task))
        if not job or job.status == "finished":
            return False
        log("codex.cancelling", level="info", session=session, task=task)
        job.status = "cancelling"
        if not job.owner.cancelling():
            job.owner.cancel()
        return True

    def _caller(self, grant: str) -> _Execution:
        for job in self._active.values():
            if job.grant == grant and job.status == "running" and not job.stopping:
                return job
        raise FlowError("not_found", "The task grant has expired.")

    def materials(self, grant: str) -> Path:
        return self._caller(grant).directory

    def manage(self, request: Manage) -> dict:
        caller = self._caller(request.grant)
        if caller.compact:
            raise FlowError("forbidden")
        targets = {
            job.task: job
            for job in self._active.values()
            if job.session == caller.session and job is not caller and not job.compact
        }
        log(
            "codex.manage",
            session=caller.session,
            task=caller.task,
            verb=request.action,
            targets=len(targets),
        )
        if request.action == "list":
            caller.observed = {key: value.grant for key, value in targets.items()}
            return {
                "tasks": [
                    {"task_id": job.task, "revision": job.revision, "title": job.hint, "status": job.status}
                    for job in targets.values()
                ]
            }

        target = targets.get(request.task_id)
        if target is None:
            raise FlowError("not_found", "No such manageable task.")
        if request.revision != target.revision or caller.observed.get(target.task) != target.grant:
            raise FlowError("conflict", "Refresh the task list before changing a task.")
        if caller.edits_closed.is_set() or caller.revision != 1:
            raise FlowError("conflict", "This instruction expired. Nothing changed.")
        authorized = explicit_target(
            caller.user_text, request.action, request.subject.strip(), {k: v.hint for k, v in targets.items()}
        )
        if authorized != target.task:
            raise FlowError("ambiguous", "Ask which task the user means. Nothing changed.")
        if target.status not in {"queued", "running"} or target.owner.cancelling():
            raise FlowError("conflict", "A change is already pending.")
        # No await between checking, consuming the turn's authorization and the mutation.
        caller.edits_closed.set()
        if request.action == "cancel":
            self.cancel(target.session, target.task)
        else:
            # Supersede the worker, preserving the outer task awaited by the foreground.
            target.status = "updating"
            target.user_text = caller.user_text
            target.worker.cancel()
        return {"task_id": target.task, "revision": target.revision, "status": target.status}

    async def run(
        self,
        session: str,
        task: str,
        hint: str,
        directory: Path,
        *,
        model: Model | None = None,
        compact: bool = False,
        user_text: str = "",
        edits_closed: asyncio.Event | None = None,
    ) -> str:
        model = model or configured_model()
        key = (session, task)
        if key in self._active:
            raise ValueError("Duplicate active task")
        job = _Execution(
            session,
            task,
            hint,
            directory,
            user_text,
            compact,
            asyncio.current_task(),
            edits_closed or asyncio.Event(),
        )
        self._active[key] = job
        try:
            while True:
                job.status = "queued"
                job.grant = uuid4().hex
                log("codex.queued", level="info", session=session, task=task, revision=job.revision)
                job.worker = asyncio.create_task(self._execute(job, model))
                try:
                    with log.span(
                        "codex.job", level="info", session=session, task=task, revision=job.revision
                    ):
                        return await job.worker
                except asyncio.CancelledError:
                    if job.status != "updating" or job.owner.cancelling():
                        raise
                job.revision += 1
                job.directory = await asyncio.to_thread(revise, job.directory, job.revision, job.user_text)
                job.observed.clear()
        finally:
            del self._active[key]

    async def _execute(self, job: _Execution, model: Model) -> str:
        wrapper = self.compact if job.compact else self.delegate
        async with self._summaries if job.compact else self._delegates:
            job.status = "running"
            log("codex.running", session=job.session, task=job.task, revision=job.revision, model=model)
            prompt = f"{job.hint}\n\n[{job.task} · v{job.revision}] history.md"
            for attempt in (1, 2):
                try:
                    with log.span(
                        "codex.reply", level="info", session=job.session, task=job.task, attempt=attempt
                    ):
                        reply = await wrapper.reply(
                            prompt, model=model, injected_job_kwargs={"grant": job.grant}
                        )
                except (ConnectionError, TimeoutError):
                    if job.stopping:
                        raise asyncio.CancelledError from None
                    # Only compaction is read-only. Retrying a delegate could repeat a write.
                    if not job.compact or attempt == 2:
                        raise
                    log("codex.retry", level="info", session=job.session, task=job.task)
                    job.grant = uuid4().hex
                    job.observed.clear()
                    continue
                break
            if job.stopping:
                raise asyncio.CancelledError
            job.status = "finished"
            if reply["status"] != "completed":
                raise RuntimeError(reply.get("error") or f"Codex {reply['status']}")
            text = reply["result"].strip()
            if not text or "\x00" in text:
                raise ValueError("Invalid Codex output")
            if job.compact:
                return candidate(job.directory, text)
            return deliver(job.directory, attempt, text)
