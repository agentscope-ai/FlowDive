# Evaluation and research

## What the two tests measured

Both tests used a native Mac test entry point and the Python controller. DeepSeek V4.1 Flash handled desktop actions. A background task used Qwen3.8 Max to compare quotes. The inputs were fictional. Timings below start when the controller receives the instruction. They exclude startup and the final pause in the video.

| Event | Word | Purchase form |
| --- | ---: | ---: |
| Background task registered | 1.31 s | 1.25 s |
| First foreground input | 2.06 s | 1.78 s |
| Comparison returned | 15.09 s | 15.27 s |
| Foreground completed | 25.56 s | 28.47 s |

In both runs the first foreground action happened before the comparison finished. Measuring a speedup would require the same task without overlap under equivalent conditions. These are individual successful trials. Other attempts encountered multi-line commands, a quota error and a focus change.

The [Word test](examples.md#compare-bids-in-word) restricted input to a newly created document and checked its saved contents. The [form test](examples.md#save-a-draft-in-the-local-form) used an isolated WebKit window. Neither tested unrestricted desktop control, microphone input or context compaction. [Repeat the tests](examples.md).

## A separate H20 experiment

The [prefix reuse experiment](../../../server/docs/prefix.md) used Qwen4-35B-A3B-FP8 on one H20. It changed four images while holding about 1,600 history tokens constant. At a match granularity of 64 tokens, preparing the history first reduced median cumulative prefill time from 839.70 ms to 640.66 ms in three measured rounds per condition. Median time from the final request to the first text changed from 91.93 ms to 91.47 ms.

These are different clocks. Lower prefill work did not produce a comparable drop in the wait for final text. The default Mac app uses DashScope. The [raw measurements](../../../server/docs/h20-changing.csv) apply to the optional server experiment.

[Research index](../../../server/docs/research.md) · [Mac validation notes](../../../docs/live-validation.md) · [Roadmap](../../../ROADMAP.md)
