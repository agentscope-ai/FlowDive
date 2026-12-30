"""Single-owner foreground. Slow work runs concurrently, commits stay on this event loop."""

import asyncio
from importlib.resources import files
from uuid import uuid4

from pydantic import Field, model_validator
from reme_app import Ref, Settings, register

from ...diagnostics import log
from ...schema import Failure, Frame, Prefill, Receipt, Start
from ..background import BaseBackground
from ..inference import BaseInference, InferenceError
from ..session import BaseSession
from .base import BaseForeground
from .commands import CommandError
from .prefill import Preparation, Preview, fast_context
from .turn import Turn


class CaptureError(OSError):
    """A capture failed on the Mac. Only the requesting operation should fail."""


class DesktopSettings(Settings):
    max_steps: int = Field(40, ge=1)
    burst_steps: int = Field(12, ge=1)
    context_window: int = Field(1_000_000, ge=100)
    compact_percent: int = Field(40, ge=1, lt=100)
    wait_percent: int = Field(90, ge=1, lt=100)

    @model_validator(mode="after")
    def check_thresholds(self):
        if self.compact_percent >= self.wait_percent:
            raise ValueError("compact_percent must be below wait_percent")
        return self

    @property
    def compact_tokens(self) -> int:
        return (self.context_window * self.compact_percent + 99) // 100

    @property
    def wait_tokens(self) -> int:
        return (self.context_window * self.wait_percent + 99) // 100


@register("desktop")
class Desktop(BaseForeground):
    settings_model = DesktopSettings
    inference = Ref(BaseInference)
    session = Ref(BaseSession)
    background = Ref(BaseBackground)

    async def _start(self):
        self.connected = False
        self.language = self.app.config.language if self.app else "zh"
        prompts = files("flowdive") / "builtin" / "prompts" / self.language
        self.prompt = (prompts / "foreground.md").read_text(encoding="utf-8")
        self.review_prompt = (prompts / "review.md").read_text(encoding="utf-8")

    async def connect(self, socket):
        if self.connected:
            return await socket.close()
        self.connected = True
        try:
            await socket.accept()
            session = Conversation(self, socket, self.session.open())
            try:
                await session.ready()
                async for message in socket:
                    if message.type in {"open", "new"}:
                        selected = message.session if message.type == "open" else None
                        await session.close()
                        session = Conversation(self, socket, self.session.open(selected))
                        await session.ready()
                    else:
                        await session.receive(message)
            finally:
                await session.close()
        finally:
            self.connected = False


class Conversation:
    """The socket reader handles interrupts even while the current turn waits for I/O."""

    def __init__(self, controller, socket, journal):
        self.controller = controller
        self.socket = socket
        self.journal = journal
        self.scope = str(uuid4())
        self.turn = None
        self.runner = None
        self.pending = {}
        self.preview_turn = None
        self.resumed = asyncio.Event()
        self.resumed.set()
        self.recheck = False
        self.unrecorded = False
        self.prefill = Preparation()
        self.workers: dict[str, asyncio.Task] = {}
        self.unseen: set[str] = set()
        self.finished = False
        self.candidate = None
        self.compact_through = 0
        self.tokens = 0
        self.latest_start: Start | None = None
        self.edits_closed = asyncio.Event()
        self.closed = False
        self.shared_after = 0

    @property
    def background_allowed(self) -> bool:
        return self.latest_start is not None and self.latest_start.background

    def visible(self):
        return self.journal.visible(self.shared_after)

    def tr(self, zh, en):
        return zh if self.controller.language == "zh" else en

    async def ready(self):
        log(
            "session.ready",
            level="info",
            session=self.journal.id,
            scope=self.scope,
            restored=bool(self.journal.events),
            events=len(self.journal.events),
        )
        await self.socket.send("ready", session=self.journal.id, text=self.journal.progress or None)
        # Rebuild cards from receipts. A prior process cannot still own a live worker here.
        cards = {e.task: e for e in self.journal.events if e.task}
        for task, event in cards.items():
            if event.outcome:
                await self.task_status(task, event.outcome, event.text)
            else:
                await self.task_status(task, "failed", self.tr("上次会话未交付结果", "No prior result"))

    async def status(self, state, text, **fields):
        await self.wait_until_resumed()
        log("turn.status", level="info", session=self.journal.id, turn=self.turn, state=state)
        await self.socket.send("status", turn=self.turn, state=state, text=text, **fields)

    async def wait_until_resumed(self):
        task = asyncio.current_task()
        while self.runner is task and not task.cancelling():
            if self.resumed.is_set():
                return
            await self.resumed.wait()
        raise asyncio.CancelledError

    async def receive(self, message):
        if isinstance(message, (Start, Prefill)):
            log(
                "turn.receive",
                level="info",
                session=self.journal.id,
                scope=self.scope,
                turn=message.turn,
                kind=message.type,
                restored=bool(self.journal.events),
            )
            if isinstance(message, Prefill):
                # The microphone owns a separate preview, never the running action.
                self.edits_closed.set()
                self.preview_turn = message.turn
                self.resumed.clear()
                self.recheck = self.runner is not None
                self.prefill.start(self.preview(message.turn))
                log("voice.pause", level="info", turn=message.turn, active=self.runner is not None)
            else:
                preview = self.prefill.latest if self.preview_turn == message.turn else None
                self.interrupt(replacing=True)
                self.turn = message.turn
                self.compact_through = 0
                self.latest_start = message
                self.unrecorded = True
                self.edits_closed = asyncio.Event()
                self.runner = asyncio.create_task(self.run(message, preview))
        elif message.type == "resume":
            # The Mac owns the input gate. Never replace an active turn or replay a restored card.
            if (
                not self.finished
                or self.runner
                or self.preview_turn
                or not self.background_allowed
                or message.task not in self.unseen
            ):
                return
            self.turn = message.turn
            self.finished = False
            self.unrecorded = False
            request = self.latest_start.model_copy(update={"turn": message.turn})
            log("delegate.resume", level="info", session=self.journal.id, turn=self.turn, task=message.task)
            self.runner = asyncio.create_task(self.run(request, None, message.task))
        elif message.type == "discard":
            if message.turn == self.preview_turn:
                log("voice.discard", level="info", turn=message.turn, active=self.runner is not None)
                self.end_preview()
            else:
                log("turn.stale", turn=message.turn, kind=message.type)
        elif message.type == "stop":
            self.interrupt()
        elif message.type == "revoke":
            await self.reset()
        elif message.type == "cancel":
            await self.cancel_task(message.task)
        else:
            # A receipt settles its own action even if the foreground has moved on.
            if isinstance(message, Receipt):
                if not self.journal.settle(message):
                    log("desktop.unexpected_reply", turn=message.turn, request=message.id)
                    return
                reply = message.id
                log(
                    "desktop.receipt",
                    turn=message.turn,
                    request=reply,
                    outcome=message.outcome,
                    reason=message.reason,
                )
            else:
                reply = message.request
            future = self.pending.get((message.turn, reply))
            if message.turn in (self.turn, self.preview_turn) and future is not None and not future.done():
                future.set_result(message)
            else:
                log("turn.stale", turn=message.turn, kind=message.type)

    def end_preview(self):
        self.prefill.cancel()
        self.preview_turn = None
        self.resumed.set()

    def interrupt(self, *, replacing=False):
        # Withdraw pending edits even after the runner has returned. Keep ordinary work alive.
        if self.turn:
            log(
                "turn.interrupt",
                session=self.journal.id,
                turn=self.turn,
                pending=bool(self.pending),
                replacing=replacing,
            )
        self.edits_closed.set()
        self.finished = False
        self.unseen.clear()
        self.turn = None
        if self.runner and not self.runner.done():
            self.runner.cancel()
            if replacing:
                # An addendum can arrive before the original screenshot was saved.
                if self.unrecorded:
                    self.journal.append("user", self.latest_start.text)
            else:
                self.journal.append("interrupted", "User took control. Discard previous pending actions.")
        self.runner = None
        self.recheck = False
        self.end_preview()

    async def reset(self):
        log("session.reset", level="info", session=self.journal.id, scope=self.scope, closed=self.closed)
        previous = self.runner
        self.interrupt()
        self.latest_start = None
        self.candidate = None
        self.tokens = 0
        for job in self.workers.values():
            if not job.cancelling():
                job.cancel()
        await asyncio.gather(
            *self.workers.values(),
            *([previous] if previous else []),
            return_exceptions=True,
        )
        self.workers.clear()
        self.shared_after = len(self.journal.events)
        self.scope = str(uuid4())

    async def close(self):
        if not self.closed:
            self.closed = True
            await self.reset()

    async def request(self, kind, key, *, turn, **payload):
        future = asyncio.get_running_loop().create_future()
        self.pending[turn, key] = future
        try:
            with log.span("desktop." + kind, request=key, turn=turn):
                await self.socket.send(kind, turn=turn, **payload)
                async with asyncio.timeout(30):
                    reply = await future
            if isinstance(reply, Failure):
                log("desktop.failed", level="error", turn=turn, request=key, session=self.journal.id)
                raise CaptureError(reply.text)
            if not isinstance(reply, Frame if kind == "capture" else Receipt):
                raise TypeError("Unexpected desktop response")
            return reply
        finally:
            self.pending.pop((turn, key), None)

    async def capture(self, turn):
        key = str(uuid4())
        try:
            frame = await self.request("capture", key, request=key, turn=turn)
        except TimeoutError:
            raise CaptureError(
                self.tr("截图超时，请检查屏幕共享", "Capture timed out. Check screen sharing.")
            ) from None
        with log.span("frame.decode", frame=frame.frame, request=key):
            return frame, await asyncio.to_thread(frame.decode)

    async def preview(self, turn):
        with log.span("prefill.preview", session=self.journal.id, scope=self.scope, turn=turn):
            events = fast_context(self.visible(), len(self.journal.events) + 1)
            frame, jpeg = await self.capture(turn)
            messages = await asyncio.to_thread(self.journal.messages, self.controller.prompt, events)
            return Preview(frame, jpeg, events, messages)

    async def run(self, message, preview, delivery=None):
        try:
            with log.span(
                "turn",
                level="info",
                session=self.journal.id,
                scope=self.scope,
                turn=self.turn,
                chars=len(message.text),
                background=message.background,
                model=message.model,
                slow=message.slow,
            ):
                await Turn(self, message, preview, delivery).run()
        except Exception as exc:  # noqa: BLE001 — isolate each turn without logging user content
            if self.runner is not asyncio.current_task():
                return
            if isinstance(exc, CommandError):
                reason = self.tr(*exc.description)
                await self.status("error", self.tr(f"{reason}，本步未执行", f"{reason}. No action taken."))
            elif isinstance(exc, CaptureError):
                await self.status("error", str(exc))
            elif isinstance(exc, InferenceError):
                await self.status(
                    "error", self.tr("推理服务不可用", "Inference unavailable") + f" · {exc.code}"
                )
            elif isinstance(exc, TimeoutError):
                await self.status(
                    "hold", self.tr("未收到操作回执，请检查屏幕", "No receipt. Check the screen.")
                )
            else:
                await self.status(
                    "error", self.tr("画面或指令无效，已停止", "Invalid image or command. Stopped.")
                )
        finally:
            if self.runner is asyncio.current_task():
                self.runner = None
                self.turn = None
                self.commit_candidate()
                self.maybe_compact()

    async def task_status(self, name, state, text):
        log("delegate.state", level="info", session=self.journal.id, task=name, state=state)
        if not self.closed:
            await self.socket.send("task", session=self.journal.id, task=name, state=state, text=text)

    async def delegate(self, hint):
        name = f"D{1 + sum(e.kind == 'task' for e in self.journal.events)}"
        events = self.visible()
        self.journal.append("task", hint, task=name)
        self.workers[name] = asyncio.create_task(
            self.deliver(name, hint, self.latest_start, events, self.edits_closed)
        )
        await self.task_status(name, "running", hint)
        return name

    async def deliver(self, name, hint, request: Start, events, edits_closed):
        try:
            with log.span("delegate.export", task=name, events=len(events)):
                directory = await asyncio.to_thread(self.journal.export, name, events)
            result = await self.controller.background.run(
                self.journal.id,
                name,
                hint,
                directory,
                model=request.model,
                user_text=request.text,
                edits_closed=edits_closed,
            )
            state = "completed"
        except asyncio.CancelledError:
            state, result = "cancelled", self.tr("已取消", "Cancelled")
        except Exception as exc:  # noqa: BLE001 — SDK failures must settle the waiting task
            log("delegate.failed", level="error", task=name, error=type(exc).__name__)
            state, result = "failed", self.tr("后台执行失败，请检查模型配置", "Background execution failed")
        self.journal.append("result", result, task=name, outcome=state)
        if state == "completed":
            self.unseen.add(name)
        await self.task_status(name, state, result)
        return state

    async def cancel_task(self, name):
        job = self.workers.get(name)
        if job and not job.done() and not job.cancelling():
            if not self.controller.background.cancel(self.journal.id, name):
                job.cancel()
            await self.task_status(name, "cancelling", self.tr("正在取消", "Cancelling"))

    async def wait_for(self, name):
        job = self.workers.get(name)
        if not job:
            await self.status("hold", self.tr("没有在等待的任务", "No matching task"))
            return False
        await self.status("waiting", self.tr(f"等待 {name}", f"Waiting for {name}"), task=name)
        state = await asyncio.shield(job)
        del self.workers[name]
        if state != "completed":
            await self.status("hold", self.tr(f"{name} 未完成", f"{name} did not complete"))
            return False
        return True

    def maybe_compact(self):
        """Freeze a committed prefix at a step boundary. The foreground can keep appending."""
        current = self.workers.get("compact")
        if self.candidate or not self.background_allowed or (current and not current.done()):
            return
        if self.tokens < self.controller.settings.compact_tokens:
            return
        events = self.visible()
        # A failed attempt must not resubmit the same snapshot as the turn exits.
        if not events or events[-1].seq == self.compact_through:
            return
        if not any(e.kind == "user" or e.kind == "observation" for e in events):
            return
        self.compact_through = events[-1].seq
        log("compact.trigger", level="info", session=self.journal.id, tokens=self.tokens, events=len(events))
        self.workers["compact"] = asyncio.create_task(self.compact(events, self.latest_start.model))

    async def compact(self, events, model):
        try:
            directory = await asyncio.to_thread(self.journal.export, "compact", events)
            text = await self.controller.background.run(
                self.journal.id, "compact", "Summarize history.md", directory, model=model, compact=True
            )
            if not text.strip() or not self.background_allowed:
                return
            # The worker can only propose a prefix. The foreground commits it between generations.
            log("compact.candidate", level="info", session=self.journal.id, events=len(events))
            self.candidate = (events, text)
            if self.turn is None and self.preview_turn is None:
                self.commit_candidate()
        except Exception as exc:  # noqa: BLE001 — a failed optional summary keeps the current history
            log("compact.failed", level="error", session=self.journal.id, error=type(exc).__name__)

    def commit_candidate(self):
        if self.candidate:
            events, text = self.candidate
            self.candidate = None
            if self.background_allowed and self.visible()[: len(events)] == events:
                self.journal.append("summary", text, through=events[-1].seq)
                # Last Fast usage describes the old prefix, not the new summary and tail.
                self.tokens = 0
                log("compact.commit", level="info", session=self.journal.id, events=len(events))
            else:
                log("compact.discard", session=self.journal.id)
