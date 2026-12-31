# Run your first task

**Start with text and one DashScope API key.** You'll need macOS 14+, Git, Python 3.12 and Xcode command line tools with Swift 5.10+. Try the first action without a GPU, microphone or background access.

## 1. Install

```bash
git clone https://github.com/agentscope-ai/FlowDive.git
cd FlowDive
python3.12 -m venv .venv
make setup
```

Setup downloads the dependencies. Check your tools with `swift --version` and `python3.12 --version`. The Makefile picks up the project’s `.venv` automatically.

## 2. Set up .env

```bash
cp -n .env.example .env
open -e .env
```

Paste your DashScope key after `export FLOWDIVE_API_KEY=`, then save and close the file. The [template](../../../.env.example) sets `FLOWDIVE_BASE_URL` to DashScope and `FLOWDIVE_MODEL` to `deepseek-v4.1-flash-1214`. The copy command preserves any existing `.env`.

## 3. Launch

```bash
source .env && make app
```

Keep the terminal open. The interface defaults to Chinese. For English, use `source .env && FLOWDIVE_LANGUAGE=en make app` instead. Open a blank TextEdit document and move private windows off the display. Click the bird in the menu bar, start a session, select one display and grant Screen Recording and Accessibility when prompted.

**Try “Point to the File menu.”** Click the middle of the floating bar and type the request. Look for a brief ring around the menu. **Esc** stops foreground actions. Turn off sharing from the display menu when finished.

During sharing, FlowDive can click and type automatically. Screenshots, instructions and relevant history go to your model provider. Requests may incur charges. [Data and permissions](privacy.md)

To launch again, repeat step 3 from the project directory. To verify the installation without paid inference, run `make check` and `make test` after step 1. Running `make build` alone creates `macos/.build/FlowDive.app`.

## Model settings

The default model only needs your key. To change providers, use local speech or enable background tasks, see [Models and optional features](settings.md).

## Troubleshooting

| Symptom | Check |
| --- | --- |
| The menu bar app cannot start its controller | Run `make setup` from the repository root, then launch with `make app`. |
| The display is unavailable | Grant Screen Recording to the current app build, restart and choose the display again. |
| Input is blocked | Check Accessibility for FlowDive and the target application. Return focus to the intended document. |
| The model returns an error | Check that the shell loaded the key and the selected model is available for that account. Restart after editing `.env`. |

When reporting an issue, include the failing step and error code. Omit credentials, screenshots and raw logs. [Review what FlowDive stores](privacy.md#local-records).
