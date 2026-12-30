# Desktop evaluation

A buyer needs 12 chairs. While a background task compares three delivered prices, can the Mac get started? Does it save the right result? **Both runs sent the first desktop input before the comparison finished. Both saved results passed independent checks.**

## When does the clock start?

Each column shows one successful run. All times are seconds since the instruction reached the Python controller. They exclude startup, the final pause in the recording and the checks performed after completion.

| Event | Microsoft Word | Local purchase form |
| --- | ---: | ---: |
| Background task registered | 1.31 s | 1.25 s |
| First foreground input | 2.06 s | 1.78 s |
| Comparison returned | 15.09 s | 15.27 s |
| Foreground reported completion | 25.56 s | 28.47 s |

In Word, the cursor moved to the end of the document at 2.06 s. The quote arrived at 15.09 s. This shows that the two tasks overlapped. Measuring time saved would require an equivalent sequential run.

Both recordings used fictional quotes and live models. DeepSeek V4.1 Flash controlled the desktop and Qwen3.8 Max compared quotes. The current app [shares one model configuration](settings.md#model-settings) across both tasks. Record the model you use when repeating the test. Other attempts encountered multi-line commands, a quota error and a focus change. These two successes cannot establish a pass rate.

## What proves the result was saved?

- **[Word test](examples.md#compare-bids-in-word)**. The winning total was 12 × $42 + $36 = $540, saving $276 over the next bid of $816. The [verifier](../../../scripts/word/document.py) reopened the new file from disk, checked the original paragraphs and table and found exactly one added line, `Birch | Total $540 | Savings $276`.
- **[Purchase form test](examples.md#save-a-draft-in-the-local-form)**. The [native runner](../../../scripts/quotes/Native.swift) read back quantity `12`, supplier `青竹` and total `540` from WebKit local storage. It checked for one open, one save and zero submissions. The form has no ordering service.

[Repeat the examples](examples.md) starting with `scripts/quotes/native.sh --smoke` to check input without a model call. Live runs may incur charges. Inspect `run.log` and the form’s `audit.json` in the output directory. For Word, check `source_intact` and `passed`. Both tests restricted the target window and available actions. They did not cover unrestricted desktop access, microphone input or history compaction.

## Can a late result restart unfinished work?

The [original ReMe timeline](../../../docs/demo/recording.md#handoff) captures a separate handoff. Prompt 4 asked FlowDive once to open a website after saving the slide. The foreground finished at `02:47.46`. Task D1 delivered the site at `11:17.42`. FlowDive captured a fresh frame and dispatched the open command at `11:18.85`.

**1.43 seconds** elapsed from delivery to dispatch. Creating the website took 10 minutes 35 seconds. The 95-second edit shortened the wait. [Check when automatic follow-up is allowed](tasks.md).

## How can I test speech and review separately?

The [December 31, 2026 validation](../../../docs/live-validation.md) used synthesized speech saying “暂停音乐” (“Pause music”), local Silero VAD and SenseVoice, a live model and a simulated player. Both Fast alone and Fast with Slow clicked once when playing and zero times when paused. With Slow enabled, each case triggered one review.

Follow [installation](start.md) to prepare `.venv` and your model key, then run these commands from the repository root. Model calls may incur charges.

```bash
source .env
make models
.venv/bin/python tests/live/foreground.py --speech
.venv/bin/python tests/live/foreground.py --speech --slow
```

Check `ok`, `clicks` and `reviews` in the [script output](../../../tests/live/foreground.py). The `elapsed_ms` timer starts when the instruction is sent after transcription. Recognition time appears separately as `asr_ms`. This test captures neither a live desktop nor microphone input.

[Explore the separate H20 prefix reuse experiments](experiments.md)
