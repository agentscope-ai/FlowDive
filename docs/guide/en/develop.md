# Develop FlowDive

A Swift app and a Python controller run on the Mac. The controller calls the configured Responses API endpoint. The [Linux server plugin](../../../server/README.md) is a separate experiment. No Linux service is required to develop the app.

| Change | Start here |
| --- | --- |
| Capture and input | [Swift executor](../../../macos/FlowDive/Desktop/ActionExecutor.swift) |
| Voice interruption and task cards | [App session](../../../macos/FlowDive/Agent/SessionModel.swift) |
| One foreground turn | [Decision loop](../../../agent/src/flowdive/components/foreground/turn.py) |
| Background work and cancellation | [BaseBackground interface](../../../agent/src/flowdive/components/background/base.py) |
| History, snapshots and recovery | [Session journal](../../../agent/src/flowdive/components/session/local.py) |

## Integrate another Background Harness

The Background Harness runs delegated tasks and history compaction. See the [setup instructions](../../../docs/delegate.md#运行方式) for the current implementation. To integrate another framework, implement `BaseBackground`, register the adapter and adjust initialization in the [application](../../../agent/src/flowdive/application.py), then update the [component configuration](../../../agent/src/flowdive/builtin/config/default.yaml) and tool bindings. Editing `.env` alone cannot switch frameworks.

| Method | Adapter responsibilities |
| --- | --- |
| `run` | Run asynchronously with the session, task ID, hint, snapshot directory and selected model. Return a brief for a delegate or a candidate summary for `compact=True`. |
| `cancel` | Request cancellation by session and task ID. Return whether the request was accepted. Release the worker slot after cleanup. |
| `manage` | List only other active delegates in the same session. Before updating or cancelling, check the user's words, a unique target, the task revision and whether the instruction is still valid. |
| `materials` | Validate the execution grant supplied by the controller and return the task's snapshot directory to `read_material`. Reject expired grants. |

Background access is off by default. The foreground checks user consent, registers tasks, records results and decides whether to continue on the desktop. Delegates currently have native tools, `read_material` and `manage`. Compaction has only `read_material`. Both internal tools require a valid execution grant. Review [permissions](privacy.md) and use the [background tests](../../../agent/tests/test_background.py) to check session isolation, cancellation and delivery.

## Test a change

After [setup](start.md), use `make check` for controller lint and formatting. Run `make test` on the Mac to include the native offscreen loop. For focused work, use a single Python test file.

```bash
.venv/bin/python -m pytest -q agent/tests/test_compaction.py
```

The [contribution guide](../../../CONTRIBUTING.md) covers privacy, test evidence and pull requests. Check the [roadmap](../../../ROADMAP.md) before making a large change.

## Work on documentation

The site builds from both READMEs and the matching guides in `docs/guide/`. Edit the READMEs for changes to the overview, the slogan or the homepage examples. Run `make docs` with Node 22.13 or newer, then `npm --prefix github-pages run preview`. See the [site instructions](../../../github-pages/README.md) and [engineering notes in Chinese](../../../docs/index.md).

[Trace a prompt](prompts.md) · [Reproduce the examples](examples.md) · [Evaluate the results](results.md)
