"""Single-dependency replay model. Event transitions run on one Mac event loop."""

import asyncio
from dataclasses import dataclass


@dataclass(frozen=True)
class Run:
    session: str
    task: str
    revision: int
    attempt: int


@dataclass(frozen=True)
class Proposal:
    run: Run
    goal: int
    amount: int


class Gate:
    """Keep the card independent of the foreground's permission to use it."""

    def __init__(self, run):
        self.run = run
        self.goal = 1
        self.state = "running"
        self.ready = asyncio.Event()
        self.amount = None
        self.claim = None
        self.consumed = False
        self.detached = False

    def receive(self, run, amount):
        if self.state != "running" or run != self.run:
            return False
        self.amount = amount
        self.state = "completed"
        self.ready.set()
        return True

    def freeze(self, run):
        if self.state != "running" or run != self.run:
            return False
        self.state = "cancelling"
        self.ready.set()
        return True

    def confirm_exit(self, run, returncode):
        if run != self.run or returncode is None or self.state != "cancelling":
            return False
        self.state = "cancelled"
        return True

    def change_goal(self):
        self.goal += 1
        self.detached = True
        self.ready.set()

    async def resume(self, run, goal):
        if run != self.run or goal != self.goal or self.detached:
            return None
        # The event stays set when completion arrives before wait.
        await self.ready.wait()
        if self.state != "completed" or goal != self.goal or self.claim is not None:
            return None
        self.claim = Proposal(self.run, self.goal, self.amount)
        return self.claim

    def dispatch(self, proposal, target_valid):
        if (
            self.claim is None
            or self.detached
            or self.consumed
            or self.state != "completed"
            or proposal != self.claim
        ):
            return False
        # A failed target check invalidates this proposal even if focus returns.
        self.consumed = True
        return target_valid


class Slots:
    """Capacity and visibility model for one Mac. No process launcher or tools."""

    def __init__(self):
        self.active = {}
        self.pending = []
        self.seen = set()
        self.latest = {}
        # A worker can exit before the foreground uses its proposed action.
        self.completed = {}
        self.compaction = None

    def reserve_compaction(self, run):
        if self.compaction is not None or run in self.seen:
            return False
        self.compaction = run
        self.seen.add(run)
        return True

    def enqueue(self, run):
        if run in self.seen:
            return False
        key = run.session, run.task
        old = self.latest.get(key)
        if old is not None:
            if (run.revision, run.attempt) <= (old.revision, old.attempt):
                return False
            # Revoke even an already-issued proposal before the replacement queues.
            previous = self.completed.pop(old, None) or self.active.get(old)
            if previous is not None:
                previous.change_goal()
            self.cancel(old)
        self.latest[key] = run
        self.seen.add(run)
        if len(self.active) < 10:
            self.active[run] = Gate(run)
        else:
            self.pending.append(run)
        return True

    def prioritize(self, run):
        if run in self.pending:
            self.pending.remove(run)
            self.pending.insert(0, run)

    def visible(self, caller, grants):
        # Both arguments represent local controller state, never model input.
        if caller not in self.active or self.active[caller].state != "running":
            return set()
        return {
            run
            for run in (*self.active, *self.pending)
            if run.session == caller.session
            and run.task != caller.task
            and run in grants
            and self.latest[run.session, run.task] == run
        }

    def cancel(self, run):
        if run in self.pending:
            self.pending.remove(run)
            return True
        return run in self.active and self.active[run].freeze(run)

    def manage_cancel(self, caller, grants, target):
        return target in self.visible(caller, grants) and self.cancel(target)

    def release_cancelled(self, run, returncode):
        if run not in self.active or not self.active[run].confirm_exit(run, returncode):
            return False
        self._release(run)
        return True

    def release_completed(self, run, returncode):
        gate = self.active.get(run)
        if gate is None or gate.state != "completed" or returncode != 0:
            return False
        if not gate.detached and self.latest[run.session, run.task] == run:
            self.completed[run] = gate
        self._release(run)
        return True

    def _release(self, run):
        del self.active[run]
        if self.pending:
            next_run = self.pending.pop(0)
            self.active[next_run] = Gate(next_run)
