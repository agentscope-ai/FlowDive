# H20 prefix reuse experiments

When four screenshots change in a row, can the model reuse the same conversation history? In one H20 comparison, reading the history first cut **cumulative prefill time by 23.7%**. Time from the final request to the first text differed by just **0.46 ms**. The two clocks cover different parts of the work.

These experiments ran on a separate Linux inference server. The default Mac app uses the Responses API. When speech begins, the Mac [prepares history and a screenshot locally](workflow.md). This requires no H20 deployment and gives no guarantee of a remote KV cache hit.

## Four images with the same history

The [test setup](../../../server/docs/h20.md) used one H20, Qwen4-35B-A3B-FP8, vLLM and FlowDive plugin 0.1.0. About 1,600 history tokens stayed fixed. The client sent red, blue, yellow and green images in sequence, waiting for each to finish. It asked about the color of the final image only.

The [runner](../../../server/smoke.py) varied two settings. Prefix matching used the default `auto` or a 64-token boundary. All runs prefetched history and image together four times (`image_end`). Half added a history-only prefill (`history_end`) before the first image. Each row gives median times across three measured runs after warm-up.

| Match unit | History first | Tokens reused per frame | Total prefill | First text |
| --- | --- | ---: | ---: | ---: |
| auto | No | 0 | 840.42 ms | 91.57 ms |
| auto | Yes | 0 | 934.26 ms | 90.85 ms |
| 64 | No | 0 | 839.70 ms | 91.93 ms |
| 64 | Yes | 1,600 | 640.66 ms | 91.47 ms |

- **Total prefill** (`observe_ms`) sums server-reported prefill times, including the extra history pass when used.
- **First text** (`first_text_ms`) starts when the client sends the final request and ends at the first nonempty text. Prefill has already finished.

All [12 runs](../../../server/docs/h20-changing.csv) passed the green check. Under `auto`, the history was shorter than one 2,112-token cache block. The extra pass cost 93.84 ms. All four frames reused the history only when the 64-token setting was combined with **a prefill ending at the shared prefix**. This test did not measure live frame drops, speech, cross-machine transfer or concurrent load.

## Do more cache hits make replies faster?

In the [same-image comparison](../../../server/docs/h20-prefix.csv), each setting had eight short samples. The 64-token setting raised cached tokens on the final request from 0 to 960. Median time to first text went from 88.11 ms to 89.96 ms. Across 32 short and long trials with a replacement image, none reused the previous image and all answered with the new color. The [experiment report](../../../server/docs/prefix.md) kept `auto` as the default.

## What does tokenization cost near one million tokens?

A [separate experiment](../../../server/docs/latency.md) kept KV settings fixed and uploaded the full history each time. It varied whether the tokenizer reused its output for an identical long text segment. Each condition had 20 trials at 999,050 input tokens. Times are medians from the final request to first text. Answers had to equal `green` after trimming whitespace and ignoring case.

| Input | Retokenize | Reuse tokens | Correct (fresh / reuse) |
| --- | ---: | ---: | ---: |
| Repeated text | 412.93 ms | 217.31 ms | 19/20 · 16/20 |
| Text and two images | 431.99 ms | 237.58 ms | 20/20 · 20/20 |

The [stability data](../../../server/docs/h20-stability.csv) include errors in both text-only conditions. These samples cannot establish a cause or predict desktop task accuracy. The two-image task tested only the latest color.

## How to check the numbers

From the repository root, recompute the four medians with the Python standard library. No GPU or key is required. Read `observe_hits` for reuse on each frame. The separate `cached_tokens` field counts hits on the final request.

```bash
python3 - <<'PY'
import csv
from collections import defaultdict
from statistics import median

groups = defaultdict(list)
with open("server/docs/h20-changing.csv", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        groups[row["match_unit"], row["history_first"]].append(row)

assert len(groups) == 4
for key, rows in groups.items():
    assert len(rows) == 3
    times = [median(float(r[k]) for r in rows) for k in ("observe_ms", "first_text_ms")]
    hits = {r["observe_hits"] for r in rows}
    print(*key, hits, *times)
PY
```

To repeat the hardware tests, follow the [Linux server setup](../../../server/README.md) and [prefix experiment instructions](../../../server/docs/prefix.md). Start fresh instances with `FD_PREFIX_MATCH_UNIT=64` and then `auto`, one at a time. Run `smoke.py prefix` and `smoke.py changing` for each. Follow the [profiling guide](../../../server/bench/README.md) for the separate tokenization test.

[Desktop evaluation](results.md) · [More inference experiments](../../../server/docs/research.md)
