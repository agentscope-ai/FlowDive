# Context compaction and recovery

**In a long session, FlowDive replaces earlier history with a summary the next step can use.** The foreground can keep taking instructions and working on the desktop during summarization. Turn on [background tasks and compaction](tasks.md) to let the Background Harness start a read-only task at the threshold.

Imagine a much longer version of the short purchase form test. Your first instruction was “Save a draft only.” During compaction, you say “Leave the amount blank.” D1 then returns a price of $540. The next step should remember the price and still leave the field blank.

![A new summary replaces earlier history. The correction and the result from D1 stay intact.](../../figure/compaction.svg)

## How much context is in use?

The controller reads the **latest positive** `usage.total_tokens` **from Fast**, including that request’s input and output. Consecutive requests repeat much of the same history, so the controller uses the latest reading. Missing measurements leave the last valid value in place. Slow review and background usage are excluded.

For example, two requests reporting 390,000 and 410,000 tokens put the second request at **41%** of the default one-million-token window. The controller checks between steps and at the end of a turn.

| Default threshold | Tokens | Behavior |
| --- | ---: | --- |
| `compact_percent = 40` | 400,000 | With permission and no compaction pending, freeze the visible history and start a read-only task. |
| `wait_percent = 90` | 900,000 | Wait for active compaction before the next observation. If usage is still high, pause and suggest checking access, retrying or starting a new session. |

The 40% threshold determines when to start. At 41%, the snapshot includes complete events through that point, keeping messages intact across the 400,000-token mark. Both thresholds use the local window setting. A provider may enforce a lower limit, and a single large request can exceed it before the next check.

## How the summary takes effect

1. **Freeze the scope.** Suppose event 128 is the latest entry. The controller exports the previous summary, subsequent turns, actions, receipts and task results to `history.md`, with links to available screenshots in `materials/`. New events keep entering the session.
2. **Produce a candidate.** A read-only background worker inspects the snapshot through `read_material` and returns up to 16,384 characters of Markdown. The controller saves it as `summary.md`. The prompt asks for goals, constraints, corrections, verified steps, uncertain actions, task IDs and missing evidence.
3. **Check before switching.** Between generations or while idle, the controller checks background permission and compares the snapshot with the start of the visible history. If both checks pass, it appends a summary event covering entries through 128 and clears the old token reading.
4. **Keep new events.** Event 129, “Leave the amount blank,” and the result from D1 in event 130 follow the summary unchanged. The next compaction includes this summary.

## What to check on return

- **If permission is revoked, the history changes or summarization fails**, the previous context stays in place. Validation checks permission and coverage. A summary can still miss a constraint.
- **When reopening a session**, check progress, choose the display again and verify the form and task cards before continuing. Provider KV cache reuse is not guaranteed.
- **To check original events**, inspect the local `events.jsonl`. Compaction shortens future model requests. The original log and screenshots still take up disk space. See [data and permissions](privacy.md).

[Configuration](../../../agent/src/flowdive/builtin/config/default.yaml) · [Summary prompt](../../../agent/src/flowdive/builtin/prompts/en/compact.md) · [Snapshot export](../../../agent/src/flowdive/components/session/snapshot.py) · [Commit checks](../../../agent/src/flowdive/components/foreground/desktop.py) · [Compaction tests](../../../agent/tests/test_compaction.py) · [Known limitations](../../../ROADMAP.md)
