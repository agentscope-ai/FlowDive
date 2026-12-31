# Try the examples

## Make a slide and a website together

[Watch the 95-second demo](../../demo/reme-flowdive.mp4) · [Read all 15 prompts, timings and action receipts](../../../docs/demo/recording.md)

Enable [background tasks](tasks.md) in a fresh session and use text input. Ask FlowDive to look up ReMe in Chrome. Then try “Have the background agent build a three-tab guide. Open it when it’s ready, after we save the slide.” Ask it to create and save a two-column slide in PowerPoint.

- **00:15** · FlowDive registers D1 and the timeline splits.
- **00:20** · The foreground edits the slide while the background builds the page.
- **01:10** · The slide is saved. The edit shows more than eight minutes of idle time in about six seconds.
- **01:16** · The guide arrives and the foreground opens it automatically. The last two prompts ask it to switch tabs.

## Voice commands

Set up [voice input](controls.md), open a session and speak one command at a time. Check the recognized text in the floating bar. Use a new document for this exercise.

| Time | Command (translated) | Action |
| --- | --- | --- |
| 0:00 | Open QQ Music. | Bring QQ Music to the front. |
| 0:04 | Play music. | Click Play. |
| 0:07 | Pause the music. | Click Pause. |
| 0:10 | Open Word. | Switch to Microsoft Word. |
| 0:14 | Open a blank document. | Double-click the blank template. |
| 0:18 | Write a paragraph about parachuting. | Generate and insert the paragraph. |
| 0:25 | Close this document. | Press ⌘W to open the save dialog. |
| 0:28 | Save. | Click Save. |

## Prepare the Mac for the two purchasing examples

Follow the [installation steps](start.md). `make setup` includes the background dependencies. Recording requires macOS 15 or newer and the matching SDK. Install Microsoft Word and uv for the Word example. Use a terminal with Screen Recording and Accessibility permissions for that example. Keep private content out of the target window.

From the repository root, check the input path without calling a provider.

```bash
scripts/quotes/native.sh --smoke
```

Look for `Window input check` and `PASS`. This opens a disposable form and checks that the quantity field accepts input. It does not test a model.

## Compare bids in Word

Both purchasing examples use fictional prices and live model calls. The scripts show the task panel beside the test window.

The following command loads your private configuration and starts a paid run. It creates and opens a new document. Keep that document selected in Word until the run ends.

```bash
source .env
scripts/word/record.sh
```

The [instruction](../../../scripts/word/goal.txt) asks the foreground to delegate the calculation, move to the end of the document, wait for the result and save one line. The test restricts input to that document and the expected actions. It stops if Word selects a different file.

| Supplier | Unit price | Shipping per order | Total for 12 |
| --- | ---: | ---: | ---: |
| Aster | $68 | $0 | $816 |
| Birch | $42 | $36 | **$540** |
| Cedar | $79 | $0 | $948 |

The [verification script](../../../scripts/word/document.py) reads the saved file from disk. Check that `source_intact` and `passed` are true and the new line reads `Birch | Total $540 | Savings $276`. The runner leaves the document open for inspection.

## Save a draft in the local form

> “We need 12 chairs. Compare the three quotes in the background, including shipping. Fill in the quantity now, pick the cheapest supplier and save a draft. Don’t submit it.”

![The Mac enters the quantity while the background agent compares the three delivered prices.](../../figure/parallel.svg)

```bash
source .env
scripts/quotes/native.sh
```

While the background works, the foreground can fill the quantity. The local form uses different supplier names. A passing run reads back `12`, `青竹` and `540`, with one save and no submission. This page has no order service.

Each run prints a directory under `~/Movies/FlowDive/` unless you set `FLOWDIVE_RECORDINGS_DIR`. Keep the recordings, logs and session files private. See [export instructions](../../../scripts/README.md) and [what these runs measure](results.md).
