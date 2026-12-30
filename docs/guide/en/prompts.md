# Prompts and actions

The Mac accepts a user request in ordinary language. The foreground model writes a short action in English. Choose the interface and prompt language with `FLOWDIVE_LANGUAGE=en` or `FLOWDIVE_LANGUAGE=zh` before launch. The default is Chinese.

## Four model roles

| Role | Expected result | Source |
| --- | --- | --- |
| Foreground | One complete action for the latest frame | [Action prompt](../../../agent/src/flowdive/builtin/prompts/en/foreground.md) |
| Review | A verdict, evidence and the next step if needed | [Review prompt](../../../agent/src/flowdive/builtin/prompts/en/review.md) |
| Delegation | A short brief and, when useful, a longer artifact | [Task prompt](../../../agent/src/flowdive/builtin/prompts/en/delegate.md) |
| Compaction | A replacement memory with goals, evidence, restrictions and unfinished work | [Memory prompt](../../../agent/src/flowdive/builtin/prompts/en/compact.md) |

## Read a trace

Each row below describes a separate step. These examples explain the protocol. Type natural language in the floating bar.

| Example output | What the controller needs |
| --- | --- |
| `delegate:compare chair quotes` | Background permission and material for the comparison |
| `key:cmd+end` | The intended Word document and a valid keyboard target |
| `wait:D7` | A task registered as D7 and a reason to wait for its result |
| `key:cmd+s` | The right document with the intended changes already visible |

The [parser](../../../agent/src/flowdive/components/foreground/commands.py) rejects multiple commands in a single response. The optional [reviewer](../../../agent/src/flowdive/components/foreground/review.py) checks what happened. An input receipt alone cannot prove a save. The [Word example](examples.md) adds a separate disk check to verify the outcome.
