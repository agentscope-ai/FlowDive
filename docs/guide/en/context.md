# Context compaction and recovery

## How much context is in use?

FlowDive uses the latest positive `usage.total_tokens` from a foreground action request. This includes the input and generated tokens reported for that request. The controller does not add consecutive totals, which would count the same history multiple times. A missing usage report leaves the previous measurement in place.

For example, two consecutive requests reporting 390,000 and 410,000 tokens put the second request at **41%** of a configured 1,000,000-token window. The trigger is checked between steps. The provider can enforce a smaller limit than this local setting.

| Default setting | Tokens | Behavior |
| --- | ---: | --- |
| `compact_percent = 40` | 400,000 | If background access is on, start one worker on the history visible at this checkpoint. |
| `wait_percent = 90` | 900,000 | Wait for a running summary. If usage is still high after the check, pause and report the problem. |

The trigger is a percentage of the configured window. It does not cut a message at token 400,000. A single large request can exceed a provider limit before the next check.

## How the summary takes effect

1. The controller freezes a copy of the visible events. The snapshot includes earlier memory, subsequent turns and references to images.
2. Codex reads `history.md` and selected files under `materials/`. It writes a proposed `summary.md`. New turns continue to enter the original journal.
3. Between generations or while idle, the controller checks that sharing is still permitted and the same events form the start of the visible history.
4. If both checks pass, the next view uses the summary followed by the untouched newer events. The controller clears the old token measurement. The local journal still contains the original records.

## What to check on return

Open History, review the latest task results and verify the app on screen. Restoring a session does not guarantee a provider cache hit. A summary can omit an important restriction. Repeat a critical instruction such as “Save a draft only” before resuming a sensitive task.

[Configuration](../../../agent/src/flowdive/builtin/config/default.yaml) · [Compaction tests](../../../agent/tests/test_compaction.py) · [Known limitations](../../../ROADMAP.md)
