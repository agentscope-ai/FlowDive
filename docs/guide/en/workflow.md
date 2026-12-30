# How a task runs

Three suppliers quote $68, $42 and $79 per chair. Only the second supplier charges shipping, a flat $36. For 12 chairs the totals are $816, $540 and $948. FlowDive compares the totals and enters the lowest one in a draft. Always check the result.

![Three paths through a draft sheet task](../../figure/parallel.svg)

[Try the purchasing examples](examples.md) · [Run the scripts](../../../scripts/README.md)

The form test read back a quantity of 12, supplier 青竹 and a total of $540. It recorded one save and zero submissions. The separate Word test saved a recommendation for Birch at $540, saving $276 over the next bid of $816. Both demonstrations used short sessions below the compaction threshold.

## Work in parallel

| Stage | Foreground on the Mac | Background |
| --- | --- | --- |
| Delegate | Send `delegate:compare quotes` and receive a task ID such as `D7`. | Read a snapshot of the available evidence. |
| Prepare | Open the spreadsheet and locate the cell. | Compare the quotes. |
| Join | If the result is missing, use `wait:D7`. Check the latest screen before typing. | Return a brief with the price and source. |
| Verify | Check that the amount is visible and the sheet is still a draft. | Save an optional long document in the task folder. |

The foreground model chooses one action at a time. Swift checks the frame, window and relevant input target. A receipt tells the controller what was dispatched. The next screenshot helps verify the effect. The foreground uses Fast alone by default. Turn on **Extra review (Slow)** in Sharing & Permissions for an additional check starting with the next instruction. Background jobs run independently.

![How one desktop action is checked](../../figure/desktop.svg)

## Keep a long session usable

With background sharing enabled, a separate Codex worker can summarize earlier history while up to ten ordinary tasks run. The controller exports a fixed snapshot as `history.md` and `materials/`. New events keep arriving in the original journal.

- **40%** of the configured 1,000,000-token window starts asynchronous compaction. The controller uses the latest reported foreground action request total, including input and output. It does not add up successive requests.
- **At a step boundary**, the controller checks that the old prefix still matches and access is still allowed. It can replace that prefix with the summary and keep the later events.
- **90%** is the waiting threshold. The controller can pause if no valid replacement is ready. A large next request can still exceed a provider limit before that check.

A summary can omit instructions. See the [roadmap](../../../ROADMAP.md) for known limitations around summary quality, late results and recovery. Keep important restrictions explicit and inspect the draft yourself.

## Interrupt and resume

When you speak, the Mac pauses pending actions and prepares the latest screen locally. A final instruction can replace the previous request. A discarded filler can resume the old turn after a fresh check. Reopen a saved session from the menu bar, review its progress, choose a display and give the next instruction.

[Try a background task](tasks.md) · [Understand compaction](context.md) · [Explore the prompts](prompts.md)
