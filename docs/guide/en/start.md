# Run your first task

Start with typed input and a blank document. You can try the Mac controller without a microphone, a local GPU or Codex CLI.

## Check the installation

Use macOS 14 or later with Git, Python 3.12 and Swift 5.10 or later. Check `swift --version` and `python3.12 --version` first. Install the Xcode command line tools if Swift is missing.

```bash
git clone https://github.com/agentscope-ai/FlowDive.git
cd FlowDive
python3.12 -m venv .venv
make setup
make check
make test
```

The first setup downloads dependencies. The tests exercise the Python controller, the optional server plugin and a Swift loop with simulated responses. They need no paid inference. `make build` creates `macos/.build/FlowDive.app` without opening it. Use `make app` to launch FlowDive with the project’s Python interpreter.

## Start with text

1. Copy [the environment example](../../../.env.example) to `.env` if you do not have one. Keep the file private. Set `DASHSCOPE_API_KEY` and change `FLOWDIVE_LANGUAGE` to `en`. Cloud requests can incur charges.
2. Run the commands below. The app appears as a bird in the Mac menu bar.
3. Open a blank TextEdit document. Move sensitive windows off the display you plan to share.
4. Start a session, choose that display and click the middle of the floating bar. Type **Point to the File menu**. Look for a temporary ring. Press **Esc** to stop the foreground task.
5. Stop sharing from the display menu when finished.

```bash
source .env
make app
```

Read [what sharing permits](privacy.md) before trying clicks or typing. The menu bar controls remain available when the floating bar is tucked against the right edge.

Under **Sharing & permissions**, use **Assistant model** to select the model for actions, review, delegation and history compaction. DeepSeek (`deepseek-v4.1-flash-1214`) is the default. A change takes effect on your next instruction. Running tasks keep their original model.

## Optional features

- **Local speech.** Run `make models`, then enable the microphone. The installer verifies Silero VAD and SenseVoice files under `~/.flowdive/models/`. Set `FLOWDIVE_HOME` to choose another data directory.
- **Offline model import.** Put `silero_vad.onnx`, `sensevoice/model.int8.onnx` and `sensevoice/tokens.txt` under one directory. Run the command below. Existing destination files are verified before reuse.
- **Cloud speech.** Select DashScope recognition to stream microphone audio to the service. Read replies aloud is a separate switch, off by default.
- **Background work.** Install Codex CLI, check `codex --version` and enable background work in Sharing & permissions. Review [full access](privacy.md) first. Delegates can run commands, use the network and read or write local files. Codex uses the same DashScope key and base URL. Try the [quote example](workflow.md).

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
