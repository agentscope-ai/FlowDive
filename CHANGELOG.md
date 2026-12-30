# Changelog

## December 2026

- The Mac app uses the Responses API for desktop actions, review, background tasks and compaction. The default model requires only `FLOWDIVE_API_KEY`. Local voice input needs no speech credentials.
- The [quick start](docs/guide/en/start.md) walks through installation from source and a first action in TextEdit.
- [Two test cases](docs/guide/en/examples.md) cover a Word document and a purchase form. Each includes a repeatable test and [timings](docs/guide/en/results.md).
- The native Mac app supports typed requests, local speech recognition, text replies and foreground interruption.
- The Python controller requests one desktop action at a time with an optional review before completion.
- Authorized background tasks can deliver a brief and a longer document. Long sessions can be summarized while the foreground continues.
- Foreground compaction now uses the latest reported token total. The default thresholds are 40% for starting and 90% for waiting.
- A project virtual environment and an explicit local source for speech weights support independent setup.

Read the [known limitations](ROADMAP.md) and [data handling guide](docs/guide/en/privacy.md) before trying real tasks.
