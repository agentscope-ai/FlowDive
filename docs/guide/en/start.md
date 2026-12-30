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

The app supports the OpenAI Responses API only. Desktop actions, review, delegation and compaction share these three settings. The default setup needs just your key.

| Field | Default behavior |
| --- | --- |
| `FLOWDIVE_API_KEY` | Enter your provider key. Leave it empty for a loopback server that accepts requests without authentication. |
| `FLOWDIVE_BASE_URL` | Defaults to `https://dashscope.aliyuncs.com/compatible-mode/v1`. Use an HTTP(S) URL and API path. Omit `/responses`, credentials, query parameters and fragments. |
| `FLOWDIVE_MODEL` | Defaults to `deepseek-v4.1-flash-1214`. An explicit model ID overrides the saved choice. Leave it empty to select a model in **Sharing & permissions**. |

Choose a service that supports image input, streaming and reasoning effort. Review also needs JSON output. Background tasks require tool calling. After changes, run `source .env` and restart. The UI defaults to Chinese. Run `FLOWDIVE_LANGUAGE=en make app` for English.

## Optional features

- **Local speech.** Run `make models`, then enable the microphone. Recognition needs no API key. Replies appear as text. The installer verifies Silero VAD and SenseVoice files under `~/.flowdive/models/`. Set `FLOWDIVE_HOME` to choose another data directory.
- **Offline model import.** Put `silero_vad.onnx`, `sensevoice/model.int8.onnx` and `sensevoice/tokens.txt` under one directory. Run the command below. Existing destination files are verified before reuse.
- **Background work** is off by default. `make setup` includes the default runtime. [Enable delegation and compaction](tasks.md) in **Sharing & permissions**. Review [full access](privacy.md) first. Delegates can run commands, use the network and read or write local files. Try the [quote example](workflow.md).

```bash
FLOWDIVE_MODEL_SOURCE=/path/to/models .venv/bin/python -m flowdive.components.speech.download --local-only
```

## Troubleshooting

| Symptom | Check |
| --- | --- |
| The menu bar app cannot start its controller | Run `make setup` from the repository root, then launch with `make app`. |
| The display is unavailable | Grant Screen Recording to the current app build, restart and choose the display again. |
| Input is blocked | Check Accessibility for FlowDive and the target application. Return focus to the intended document. |
| The model returns an error | Check that the shell loaded the key and the selected model is available for that account. Restart after editing `.env`. |

For a report, keep the failing step and error code. Remove private information using the [reporting guide](../../../SECURITY.md).
