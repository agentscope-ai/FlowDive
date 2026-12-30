# Develop FlowDive

Start by tracing one click to decide where to make a change. The first test runs locally without calling a model or moving your mouse.

## Set up a development environment

Use macOS 14+, Python 3.12 and the Xcode Command Line Tools with Swift 5.10+. Run these commands from the repository root.

```bash
python3.12 -m venv .venv
make setup
.venv/bin/python -m pytest -q agent/tests/test_commands.py -k action_payload
```

The [command tests](../../../agent/tests/test_commands.py) parse `click:7,21` as a left click and check its coordinates and button. Once they pass, run `make build` to check the app configuration and build `macos/.build/FlowDive.app`. The Makefile finds the project's `.venv` automatically.

To use the desktop, configure the model in the [installation guide](start.md) and run `source .env && make app` in the same terminal. The Swift app starts the Python controller on your Mac. The controller calls the configured Responses API. The [experimental Linux plugin](../../../server/README.md) is optional.

## Trace a click through the code

| Question | Start here |
| --- | --- |
| Who decides the next step? | The [foreground loop](../../../agent/src/flowdive/components/foreground/turn.py) prepares the observation and calls the model. The [command parser](../../../agent/src/flowdive/components/foreground/commands.py) checks the action and coordinates. |
| Why did the click never happen? | Match frame and action IDs on the [local WebSocket](protocol.md), then inspect the checks in the [Swift executor](../../../macos/FlowDive/Desktop/ActionExecutor.swift). |
| Who pauses on a voice interruption? | The [app session](../../../macos/FlowDive/Agent/SessionModel.swift) controls input and the UI. The [Python session](../../../agent/src/flowdive/components/foreground/desktop.py) handles interruptions and resumption. |
| What survives reopening a session? | The [local journal](../../../agent/src/flowdive/components/session/local.py) stores events and images. The [snapshot exporter](../../../agent/src/flowdive/components/session/snapshot.py) prepares materials for background work. |
| How can I change background frameworks? | Follow the [Background Harness integration guide](harness.md) for execution, tool access, cancellation and delivery. |

## Test a change

| Scope | Run from the repository root |
| --- | --- |
| Controller lint and formatting | `make check` |
| History compaction | `.venv/bin/python -m pytest -q agent/tests/test_compaction.py` |
| Swift and Python integration | `.venv/bin/python tests/e2e/native.py` uses a local model stub and an offscreen text field. |
| Regression tests before submission | `make test` includes the controller, experimental plugin and end-to-end tests. |

Regular tests need no model key. The optional `make test-live` calls the configured service and may incur charges. Include a minimal reproduction, test results and untested cases in your report. Remove keys, personal paths and screen contents. Check the [roadmap](../../../ROADMAP.md) and [contribution guide](../../../CONTRIBUTING.md) before a larger change.

## Work on documentation

Both READMEs supply the homepage examples and project overviews. Keep guides in `docs/guide/en/` and `docs/guide/zh/` in sync. With Node 22.13+ and npm, build and preview from the repository root.

```bash
make docs
npm --prefix github-pages run preview
```

[Site instructions](../../../github-pages/README.md) · [Engineering notes in Chinese](../../../docs/index.md) · [Model roles](prompts.md) · [Recorded examples](examples.md) · [Evaluation results](results.md)
