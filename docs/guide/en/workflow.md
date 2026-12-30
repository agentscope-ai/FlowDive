# Shared control, interruptions and recovery

> Buy 12 chairs. Compare the delivered prices in the background. Fill in the quantity first and save a draft. Don’t submit it.

Suppose the quantity is in and you say “Leave the amount blank for now.” **What happens depends on whether the Mac has sent the input.** FlowDive can pause a pending action. Keystrokes already sent may still take effect. Check the form before making a correction.

![How a screen observation leads to an action and a receipt, with branches for corrections and false alarms](../../figure/desktop.svg)

## Can the Mac hear you while the model is working?

Yes. The Swift app and Python controller run on the same Mac. One **full-duplex WebSocket** at `ws://127.0.0.1:<port>/api/session` lets either side send a message at any time. Python runs the active turn in a separate task so it can handle interruptions while waiting for a model response or a receipt.

| Direction | Messages |
| --- | --- |
| Swift → Python | Instructions, stop signals, screenshots and action receipts. With the microphone on, Swift also sends binary audio frames. |
| Python → Swift | Local transcripts, capture requests, individual desktop actions, replies and background task updates. |

Speech recognition runs locally. Python separately sends instructions, relevant history and screenshots to the configured model service through the Responses API. [See data and permissions](privacy.md).

Follow the [Swift socket queues](../../../macos/FlowDive/Agent/SessionSocket.swift), [Python message routing](../../../agent/src/flowdive/routes.py) and [Conversation.receive](../../../agent/src/flowdive/components/foreground/desktop.py).

## From typing 12 to seeing 12

1. **Observe.** Python requests a `capture`. Swift returns a `frame` from the shared display, with the cursor position and elapsed time since input when available. Fast can also refer to earlier views from this turn, up to three images per request in total.
2. **Pick one action.** With the quantity field focused, Fast can return `type:"12"`. Otherwise it can click the field first and check the next frame before typing.
3. **Check the target.** Each desktop action names its turn, frame and action ID. Swift accepts each current frame for one dispatch at most. It checks focus before typing and compares nearby pixels before clicking. If the pointer target changes, the controller can look again and choose a fresh action once. Repeated changes pause the turn.
4. **Check the effect.** The receipt says what the Mac sent. The next screenshot shows whether the quantity field actually contains `12`. If the interface is still updating, Fast can wait and look again.

| Receipt | Meaning and next step |
| --- | --- |
| `sent` | The Mac sent the input. Check the field value, then look for the draft status after saving. |
| `not_run` | No input went out. The reason determines whether to look again or pause. A focus change can cause a pause. |
| `unknown` | Dispatch began and only part of the input may have reached the app. The default is to pause. Check before typing again. |

A missing receipt also causes a pause after a timeout. **A screenshot only shows what was visible at that instant.** A “Saved” label cannot establish what the file contains on disk.

Fast runs alone by default. Enable **Extra review (Slow)** in **Sharing & Permissions** to add a check by the same model from your next instruction. Completion proposals, replies, uncertain outcomes and repeated actions can trigger a review. Slow can report completion, suggest another step or flag uncertainty. Fast still chooses desktop actions. When the first review indicates completion, the controller takes one more frame to check for changes.

See the [Fast loop and Slow review](../../../agent/src/flowdive/components/foreground/turn.py), [DispatchGate](../../../macos/FlowDive/Agent/Message.swift) and [Mac input checks](../../../macos/FlowDive/Desktop/ActionExecutor.swift).

## What happens while you speak?

With the microphone on, local speech detection tells Swift when you start speaking. Swift pauses pending input and sends `prefill`. The original model request may still be running. Live captions are provisional and cannot trigger actions.

**This `prefill` only prepares data on the Mac.** The controller captures a preview and assembles earlier messages. It makes no new remote model call for the unfinished utterance. The preview frame cannot authorize a desktop action. Once the instruction is final, FlowDive captures a fresh frame. It can reuse prepared messages if the history prefix still matches and the encoded image if the JPEG bytes match. A server-side KV cache hit is never guaranteed.

| What happens next | How FlowDive responds |
| --- | --- |
| The final transcript says “Leave the amount blank.” | A new `start` keeps the conversation and drops pending actions from the old turn. Fast reads the correction against the latest screen. |
| The sound is classified as noise or a filler. | `discard` ends the preview. Before sending a pending model decision to Swift, the controller checks the screen again. A changed image or cursor calls for a new decision. |
| You say “Stop” during an active turn. | Foreground work stops. For immediate control, press **Esc** without waiting for transcription. |
| The recognizer cannot finalize the transcript. | FlowDive pauses and asks you to check the draft or repeat the instruction. It never acts on the partial transcript. |

A short “yes” can be a valid reply to a question from the assistant. If you interrupt a long text entry or a drag, check how far the action got before continuing.

See [Swift speech handling](../../../macos/FlowDive/Agent/SessionModel.swift), [local preparation and frame selection](../../../agent/src/flowdive/components/foreground/prefill.py) and [interruption tests](../../../agent/tests/test_desktop.py).

## Take over and continue

- **Use the Mac yourself.** A keypress, click, drag or scroll takes over the active foreground task. Moving the mouse alone briefly delays pointer actions. When paused, choose **Resume** to send “Continue” as a new instruction with a fresh view. You can also type or speak a different goal.
- **Stop the foreground.** Press **Esc** or click Stop. You can give a new instruction later. Cancel any running background task separately on its card. A late result cannot restart the stopped task.
- **Reopen a session.** Open history from the menu bar, review progress, choose **Allow and continue**, select the shared display again and give the next instruction. [See the controls](controls.md).

## Back to the purchase draft

![The foreground enters the quantity while a background task compares quotes. The lowest price goes into a draft.](../../figure/parallel.svg)

Fast issues `delegate:compare delivered prices`. The controller assigns an ID such as `D1` and hands the comparison to the [Background Harness](../../../docs/delegate.md#运行方式). Fast can fill in the quantity first and use `wait:D1` only when it needs the missing result. If you asked to leave the amount blank, the brief supplies a price without authorizing the entry.

The three suppliers quote $68, $42 and $79 per chair. Only the second charges shipping, a flat $36. For 12 chairs the totals are $816, $540 and $948. In the original run, with no interruption, the local test form read back `12`, `青竹` and `540`, with one save and zero submissions. A separate Word test read the saved file back from disk and found the recommendation for Birch at $540, saving $276 over the next bid. Neither short run reached the compaction threshold.

[Reproduce both examples](examples.md) · [Background results](tasks.md) · [History compaction](context.md) · [Prompts and commands](prompts.md)
