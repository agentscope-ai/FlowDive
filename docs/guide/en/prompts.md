# Model roles and prompts

You can ask FlowDive to “compare the three quotes and save the cheapest one as a draft.” One [model configuration](settings.md) serves four roles. Each role gets its own instructions and returns a different kind of result.

## Four model roles

<!-- prompt:reader -->

| Prompt | When it runs | What it returns |
| --- | --- | --- |
| [Fast](../../../agent/src/flowdive/builtin/prompts/en/foreground.md) | Every foreground step | One action based on the latest screen, such as `type:"12"` in the quantity field. |
| [Slow](../../../agent/src/flowdive/builtin/prompts/en/review.md) | When optional review is enabled | A verdict, evidence and any next step. A keypress alone cannot prove a draft was saved. |
| [Delegate](../../../agent/src/flowdive/builtin/prompts/en/delegate.md) | When the foreground hands off independent work | A brief with the lowest delivered price and its source. A longer report can accompany it. |
| [Compact](../../../agent/src/flowdive/builtin/prompts/en/compact.md) | When a long session needs a shorter history | A summary that preserves the winning quote, the “draft only” constraint and any unresolved work. |

## Read a trace

Here is an illustrative sequence. Each row is one model response. Use ordinary language in the floating bar.

| Output | What happens before the next step |
| --- | --- |
| `delegate:compare delivered prices` | The Mac registers a [background task](tasks.md) and returns its ID, such as `D7`. |
| `type:"12"` | With the quantity field focused, the Mac enters the value. Fast checks a fresh screenshot. |
| `wait:D7` | If the cost is still missing and all independent work is done, Fast waits for that specific result. |
| `type:"540"` | Once the quotes confirm the lowest total and the amount field has focus, the Mac fills it in. |

Saving and checking the draft still remain. The [action reference](actions.md) explains what each command does. The [purchase form test](examples.md#save-a-draft-in-the-local-form) checks the saved fields, save count and submission count separately.

## Switch languages

Launch with `FLOWDIVE_LANGUAGE=en make app` for English or `FLOWDIVE_LANGUAGE=zh make app` for Chinese, the default. This setting changes the interface and prompts. Action names and shortcuts stay in English.
