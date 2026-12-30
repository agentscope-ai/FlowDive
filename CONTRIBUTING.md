# Contributing to FlowDive

[简体中文](CONTRIBUTING_ZH.md) · [Quick start](docs/guide/en/start.md) · [Roadmap](ROADMAP.md)

Start with a small change that can be checked on its own. For a new desktop action, a change to permissions or a new model provider, describe the intended behavior in an issue before implementing it. Use [private reporting](SECURITY.md) for sensitive findings.

## Set up the checkout

Use Python 3.12. The Swift tests and application build need a Mac with Swift 5.10 or newer. No provider credentials are needed for the default tests.

```bash
python3.12 -m venv .venv
make setup
make check
make test
```

| If you change | Verify |
| --- | --- |
| Controller | `.venv/bin/python -m pytest -q agent/tests` |
| Optional inference plugin | `.venv/bin/python -m pytest -q server/tests` and `.venv/bin/python -m pytest -q tests/e2e` |
| Messages, input or voice | Update the [shared fixtures](tests/fixtures/desktop.jsonl) when the contract changes. Run `.venv/bin/python tests/e2e/native.py` on macOS. |
| Documentation | Keep [English](docs/guide/en/start.md) and [Chinese](docs/guide/zh/start.md) guides in sync. Follow the [site instructions](github-pages/README.md) and run `make docs`. |

Do not run `make test-live` as part of routine CI. It requires private configuration and can incur charges.

## Submit a pull request

1. Add a failing example for a bug or describe how to reproduce it with synthetic inputs.
2. Keep changes to the Mac and Python sides consistent. Preserve one dispatch per frame and the ability to stop input.
3. Explain the user-visible change, your test commands, skipped checks and any new data sent off the Mac.
4. Review the diff for credentials, personal paths, raw transcripts and screenshots. Use fabricated examples. For visual changes, include a sanitized light and dark preview.

Keep SVG backgrounds transparent and labels in English. Make the static frame readable with reduced motion enabled. Credit sources and confirm redistribution rights before adding any third-party assets.
