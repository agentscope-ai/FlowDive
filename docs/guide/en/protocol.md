# Local WebSocket protocol

To trace a click within a `turn`, find the capture `request`, match the returned `frame` to the action, then match its `id` to the receipt. **Each live frame allows at most one dispatch.** Never replay an action just because its receipt is missing.

## Connect the app and controller

1. [Swift](../../../macos/FlowDive/Agent/AgentProcess.swift) starts `python -m flowdive` and passes a fresh `FLOWDIVE_TOKEN` in the child process environment.
2. [Python](../../../agent/src/flowdive/__main__.py) binds an ephemeral loopback port and prints `FLOWDIVE_READY <port>` to standard output when ready.
3. The [client](../../../macos/FlowDive/Agent/SessionSocket.swift) connects to `ws://127.0.0.1:<port>/api/session` with `Authorization: Bearer <token>`. The controller accepts one desktop connection at a time and sends the local `session` ID in `ready`.

Control messages, screenshots and receipts use JSON text. Audio uses binary messages. The controller calls the model through a separate [streaming HTTP connection](../../../agent/src/flowdive/components/inference/responses.py). Keep both the local token and the model API key out of examples and logs.

## Trace one click

This example follows a successful click through completion, omitting intermediate `thinking` updates.

| Direction | Message | Fields to check |
| --- | --- | --- |
| Swift → Python | `start` | A new `turn` and the user's original `text`. The turn keeps its `model`. The `slow` and `background` flags control review and background access independently. |
| Python → Swift | `capture` | The current `turn` and a new `request`. |
| Swift → Python | `frame` | Echo `turn + request` with a new `frame` UUID, `width`, `height` and Base64 `jpeg`. On failure send `error` with `text` instead. |
| Python → Swift | `action` | `turn + frame` identify the current image. The `id` identifies the action. The `action` object carries the verb and arguments. |
| Swift → Python | `receipt` | Echo `turn + id` with `outcome`, `text` and an optional `reason`. |
| Both | `capture` → `frame` | Capture again with new request and frame IDs. Optional `after_ms` measures time since the last attempted input. |
| Python → Swift | `status` | `state=done` ends the turn. The states `thinking`, `waiting` and `say` keep it active. |

The `DispatchGate` in the [Swift message definitions](../../../macos/FlowDive/Agent/Message.swift) checks the current turn, the current frame and an unused action ID. Here is an action from the controller followed by its Swift receipt.

```json
{"type":"action","turn":"t1","frame":"0759e7c6-84f7-486e-a120-82e0ccbafc79","id":"a1","action":{"verb":"click","x":320,"y":224,"button":"left"}}
```

```json
{"type":"receipt","turn":"t1","id":"a1","outcome":"sent","text":"sent"}
```

Coordinates use screenshot pixels from the top left. The optional `cursor` gives the arrow tip at capture time. Assign a new frame ID even if the pixels match. JPEGs are limited to 4 MiB and 8,388,608 pixels. The declared dimensions must match the image.

## Interpret receipts and control changes

- `sent` means the system call returned. Inspect the next frame to check the click's effect.
- `not_run` means no input was dispatched. The turn usually pauses. A missing or ambiguous application name or a changed pointer target can trigger a fresh observation.
- `unknown` means the app attempted input but the effect is uncertain. The turn pauses by default. An active turn with Slow enabled can request another image for review.

Swift gives each action a 22-second lifetime. Python waits up to 30 seconds for a capture or receipt. A receipt timeout pauses the turn. A late receipt settles only its original action. Duplicates are ignored.

| Control messages | Handling |
| --- | --- |
| `prefill` → `discard` or `start` | A voice preview pauses further input and uses its own `turn`. Its frame cannot authorize actions. Discarding the preview triggers a screen recheck. An accepted transcript keeps the preview ID and requests a live frame. |
| `reply` → `status` | Replace the preview with the cumulative `reply.text` through the latest sentence. A final `status.state=ask` awaits the user. After `say`, keep accepting capture requests. |
| `stop` / `revoke` | Stopping or taking over invalidates foreground work. Revoking sharing also cancels background work. Input already sent cannot be withdrawn. |
| `task` / `cancel` / `resume` | Update cards by `session + task`. Cancellation carries the `task` ID. Only after normal completion, while idle and still authorized, can the Mac send a new `turn` and the `task` ID of an unread successful result to resume. |
| `history` / `open` / `new` | List sessions, open one by `session` or start a new one. The last two return `ready` without replaying desktop actions. |

## Stream microphone audio

Send `listen` with a `stream` UUID on the same connection. Wait for `asr` with `state=ready` for that stream before sending audio. Each 988-byte packet has a 28-byte header and 960 bytes of audio.

```text
0–15   stream UUID
16–19  sequence (uint32 BE, starts at 0)
20–27  Unix time (uint64 BE, ms)
28–987 PCM16 LE (16 kHz, mono, 30 ms)
```

Send `mute` to stop and choose a new `stream` when reopening the microphone. The [audio receiver](../../../agent/src/flowdive/audio.py) ignores old streams. A sequence gap or full queue stops the current stream with an `asr` error. An invalid packet length or JSON that fails the [inbound schema](../../../agent/src/flowdive/schema/message.py) makes the [router](../../../agent/src/flowdive/routes.py) close the connection with code 1008.

## Test a protocol change

Update the types on both sides and the [shared fixtures](../../../tests/fixtures/desktop.jsonl). Run the Python message and audio tests, then the offscreen integration test on a Mac. Check that the app enters the text once and the controller records a duplicate receipt only once.

```bash
.venv/bin/python -m pytest -q agent/tests/test_desktop.py agent/tests/test_audio.py
.venv/bin/python tests/e2e/native.py
```

[Protocol details in Chinese](../../../docs/protocol.md) · [Diagnostics](../../../docs/diagnostics.md) · [Background integration](harness.md) · [Developer guide](develop.md)
