# Delegate a task

A good background task has a result you can describe and enough evidence to produce it. For example, “Compare the three quotes including shipping” can run while the foreground opens a form. Editing the form stays on the Mac.

## Follow one handoff

1. Install Codex CLI and run `codex --version` in the terminal used to launch FlowDive. Turn on **Allow background tasks and compaction** in Sharing & permissions. Delegates have [full access](privacy.md) to run commands, use the network and read or write local files.
2. Open the test quotes and ask for a comparison. The foreground can issue `delegate:compare delivered prices`. The controller assigns an ID such as `D7` and displays a task card.
3. The foreground can enter the quantity immediately. If the quote is still missing, `wait:D7` waits for that one task. The ID comes from registration.
4. The result returns as a brief. The foreground checks the current window before using it. Open the completed task to inspect its result.

You can ask for a follow-up in advance. For example, “Build a page in the background and open it after we save the slide.” If the foreground finishes first, FlowDive checks a fresh screenshot when the page arrives and follows the original request. Leave out “open it” if you only want the file. Stopping, taking over the keyboard or mouse, or ending screen sharing disables automatic continuation.

## Inspect the files

For a first attempt, a task directory under `~/.flowdive/sessions/<session>/` can look like this.

```text
tasks/D7/v1/
├── history.md
├── materials/
└── attempt-1/out/
    ├── result.md
    └── artifact.md
```

The optional `artifact.md` holds a longer deliverable. A snapshot captures evidence at handoff. Later corrections do not silently rewrite the files. Treat these files as private. See [how memory uses snapshots](context.md).

## Change or cancel work

Name the task in a correction, such as “Cancel the chair comparison.” For a direct cancellation, click Cancel on the matching task card and verify its state. A request to cancel is not confirmation that work stopped. Up to ten ordinary jobs can run alongside one compaction worker. The compaction worker cannot manage ordinary jobs.

[Try the recorded example](examples.md) · [Read the delegation prompt](prompts.md)
