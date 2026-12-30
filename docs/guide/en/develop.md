# Develop FlowDive

A Swift app and a Python controller run on the Mac. The controller calls DashScope over HTTPS. The [Linux vLLM plugin](../../../server/README.md) is a separate experiment. No Linux service is required to develop the app.

| Change | Start here |
| --- | --- |
| Capture and input | [Swift executor](../../../macos/FlowDive/Desktop/ActionExecutor.swift) |
| Voice interruption and task cards | [App session](../../../macos/FlowDive/Agent/SessionModel.swift) |
| One foreground turn | [Decision loop](../../../agent/src/flowdive/components/foreground/turn.py) |
| Background work and cancellation | [Codex scheduler](../../../agent/src/flowdive/components/background/codex.py) |
| History, snapshots and recovery | [Session journal](../../../agent/src/flowdive/components/session/local.py) |

## Test a change

After [setup](start.md), use `make check` for controller lint and formatting. Run `make test` on the Mac to include the native offscreen loop. For focused work, use a single Python test file.

```bash
.venv/bin/python -m pytest -q agent/tests/test_compaction.py
```

The [contribution guide](../../../CONTRIBUTING.md) covers privacy, test evidence and pull requests. Check the [roadmap](../../../ROADMAP.md) before making a large change.

## Work on documentation

The site builds from both READMEs and the matching guides in `docs/guide/`. Edit the READMEs for changes to the overview, the slogan or the homepage examples. Run `make docs` with Node 22.13 or newer, then `npm --prefix github-pages run preview`. See the [site instructions](../../../github-pages/README.md) and [engineering notes in Chinese](../../../docs/index.md).

[Trace a prompt](prompts.md) · [Reproduce the examples](examples.md) · [Evaluate the results](results.md)
