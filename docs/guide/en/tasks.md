# Delegate a task

Let the background agent compare prices while the foreground fills in the quantity. With the purchase form and quotes open, try this request.

> We need 12 chairs. Compare the three quotes in the background, including shipping. Enter the quantity now, pick the cheapest supplier and save a draft. Do not submit it.

The [installation step](start.md) `make setup` includes the dependencies for the default Background Harness. Under **Sharing & permissions**, turn on **Allow background tasks and compaction**.

**Background access is off by default.** Once enabled, delegates have [full access](privacy.md) within the Mac process’s permissions. They can run commands, use the network and read or write files beyond the shared display without further approval. Compaction can only read the snapshot.

## Follow one handoff

1. The foreground issues `delegate:compare delivered prices`. The Mac registers the task, returns an ID such as `D1` and shows a task card. You never need to type these internal commands.
2. The controller takes a snapshot of the conversation, any earlier summary, action receipts and relevant screenshots. The background agent uses the short instruction and snapshot to compare prices while the foreground enters `12`.
3. If the total is still missing when needed, the foreground issues `wait:D1` using the registered ID. A plain `wait` just gives the screen half a second to update.

![D1 receives a snapshot and returns a brief. The foreground may still be working, waiting for D1 or already done.](../../figure/delegate.svg)

## When the result arrives

FlowDive adds the brief to the conversation and updates the task card. The next step depends on what the foreground is doing.

| Foreground state | What happens next |
| --- | --- |
| Still working | The current action continues. At the next step, the foreground checks the brief and a fresh screenshot before filling the form. |
| Waiting for `D1` | Only a successful D1 can resume this step. If D1 fails or is cancelled, the foreground pauses. |
| Finished with `done` | An unread result can trigger a fresh screen check for follow-up work you explicitly requested. Sharing and background access must still be active. The foreground must be idle, with no takeover, input in progress, draft or open panel. |

For example, “Build a page in the background and open it after we save the slide.” See the third case at [01:16 in the demo](examples.md#make-a-slide-and-a-website-together). If you only want the file, say “Save the file without opening it.” Stopping, taking over, ending screen sharing or reopening a past session prevents automatic continuation.

## Inspect the files

Open a completed task card to read the brief. **Show task files in Finder** interrupts any active foreground work, so wait until it finishes. By default, files are under `~/.flowdive/sessions/<session>/`.

```text
tasks/D1/v1/
├── history.md
├── materials/
└── attempt-1/out/
    ├── result.md
    └── artifact.md
```

`history.md` links to screenshots in `materials/`. The brief goes in `result.md`, with longer text in an optional `artifact.md`. Keep [snapshots and session files](context.md) private.

## Change or cancel work

- **Change a task** by naming it. Try “Update D1 to compare pre-tax totals.” The task keeps its ID. The original snapshot stays in `v1/` and the correction goes into `v2/`.
- **Cancel a task** by saying “Cancel D1” or clicking **Cancel** on its card. Wait for **Cancelling** to change to **Cancelled**. Esc stops only the foreground. Cancellation cannot undo earlier file writes or network requests.

Up to ten delegates can run at once. When you ask to change or cancel a task, the `manage` tool lists only other active delegates in the same session. The Mac checks your wording, the target and its version before acting. A separate read-only worker handles history compaction and cannot manage delegates.

[Try the purchase form](examples.md#save-a-draft-in-the-local-form) · [Check the website handoff timeline](../../../docs/demo/recording.md#handoff) · [Read the delegation prompt](prompts.md)
