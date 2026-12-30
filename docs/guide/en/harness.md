# Integrate another Background Harness

A Background Harness takes a session snapshot and runs a delegated task or summarizes history. The foreground checks permission, registers tasks, records results and decides what to do on the desktop. **To change frameworks, implement [`BaseBackground`](../../../agent/src/flowdive/components/background/base.py) and register the component.** The model settings in `.env` only select a model and configure its connection. See [setup details](../../../docs/delegate.md#运行方式) for the current implementation.

## 1. Trace a handoff

Suppose the user says “Compare the two quotes. Don't place an order yet.” The [foreground controller](../../../agent/src/flowdive/components/foreground/desktop.py) registers `D1` and exports visible history to `sessions/<session>/tasks/D1/v1/`. This example shows the adapter call with `directory` pointing to that snapshot.

```python
brief = await background.run(
    session_id, "D1", "Compare quotes", directory,
    model=request.model,
    user_text=request.text,
    edits_closed=edits_closed,
)
```

- `hint` is a short task label. Read `user_text` for the user's words and `history.md` and its links under `materials/` for constraints and evidence.
- `model` captures the choice at launch. Running tasks keep their model.
- `edits_closed` is an `asyncio.Event` shared by the turn. The instruction loses permission to modify other tasks when the user starts speaking, sends a new request, stops the turn or one change succeeds.

History compaction calls the same `run` with `task="compact"` and `compact=True`. The adapter returns a candidate summary. The foreground checks the corresponding history range before adopting it.

## 2. Implement four methods

| Method | Required behavior |
| --- | --- |
| `async run(...)` | Identify active work by `(session, task)` and bind tools for that execution. Return a string on success, raise on failure and propagate `CancelledError` after cleanup. |
| `cancel(session, task)` | Return a boolean immediately to signal acceptance. Block late delivery and release the slot only after cleanup. |
| `materials(grant)` | Validate the host-supplied grant and return the current task's snapshot directory. Reject expired, cancelled or superseded executions. |
| `manage(request)` | List only other active delegates in the same session. Before changing or cancelling one, verify the last listing, target revision, user wording, unique match and permission to edit. |

Reuse [`read_material`](../../../agent/src/flowdive/steps/read_material.py) for `history.md` and relative paths under `materials/`. The host injects `grant`. The model provides only the path and optional offset. When text ends with `[next offset=16384]`, continue reading the same file at that offset. Read images from offset 0.

Restrict [`manage`](../../../agent/src/flowdive/steps/manage.py) to ordinary delegates. For an explicit “Cancel D1” request, the managing task calls `list` first to get the revision, then supplies the corresponding [request fields](../../../agent/src/flowdive/schema/task.py). A hint alone cannot authorize cancellation.

```json
{"action":"cancel","task_id":"D1","revision":1,"subject":"D1"}
```

## 3. Verify a deliverable

A delegate returns a brief and can include a longer document after a line containing only `---`. Run this example with the project Python. It writes only to a temporary directory.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from flowdive.components.background.delegate import deliver

with TemporaryDirectory() as temp:
    root = Path(temp)
    brief = deliver(root, 1, "A costs less.\n---\nA: $100\nB: $125")
    out = root / "attempt-1" / "out"
    assert (out / "result.md").read_text() == brief
    assert (out / "artifact.md").read_text() == "A: $100\nB: $125"
    print(brief)
```

The [delivery helper](../../../agent/src/flowdive/components/background/delegate.py) adds an `artifact.md` link to the brief. The initial brief can contain up to 4,096 characters and the document up to 256,000. Compaction uses [`candidate`](../../../agent/src/flowdive/components/background/compact.py) to write up to 16,384 characters to `summary.md`. Before calling either helper, reject incomplete, blank or NUL-containing output. A delegate may already have written files, so never replay it automatically after a connection failure.

## 4. Register and test the adapter

1. Implement the adapter in `components/background/` with `@register("team_background")`. Add its module to `FlowDive.backends` in the [application](../../../agent/src/flowdive/application.py). Adjust service setup and role prompt loading in `configure` for the new framework.
2. Set `components.background.default.backend` to the same name in the [component configuration](../../../agent/src/flowdive/builtin/config/default.yaml). Update `refs`, `settings` and tool bindings as needed. Keep `expose: false` on both internal jobs.
3. Use the `pool` and `Preview` examples in the [background tests](../../../agent/tests/test_background.py) to inject the new implementation. Check the default component in the [registration test](../../../agent/tests/test_api.py). Start with a simulated delivery, then test late output after cancellation, cross-session access and expired grants.

```bash
.venv/bin/python -m pytest -q agent/tests/test_api.py agent/tests/test_background.py agent/tests/test_compaction.py
```

Background access is off by default. Up to 10 delegates can currently run at once. Their native tools can run commands, use the network and read or write files outside the snapshot. Only one read-only compaction can run at a time, with access to `read_material` alone. Check [permissions](privacy.md) and [when results reach the foreground](tasks.md) before shipping a new integration.
