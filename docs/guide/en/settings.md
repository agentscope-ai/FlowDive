# Models and optional features

## Model settings

The app supports the OpenAI Responses API only. Desktop actions, review, delegation and compaction share these three settings. The default setup needs just your key.

| Field | Default behavior |
| --- | --- |
| `FLOWDIVE_API_KEY` | Enter your provider key. Leave it empty for a loopback server that accepts requests without authentication. |
| `FLOWDIVE_BASE_URL` | Defaults to `https://dashscope.aliyuncs.com/compatible-mode/v1`. Use an HTTP(S) URL and API path. Omit `/responses`, credentials, query parameters and fragments. |
| `FLOWDIVE_MODEL` | Defaults to `deepseek-v4.1-flash-1214`. An explicit model ID overrides the saved choice. Leave it empty to select a model in **Sharing & permissions**. |

Choose a service that supports image input, streaming and reasoning effort. Review also needs JSON output. Background tasks require tool calling. After changes, run `source .env` and restart. The UI defaults to Chinese. Run `FLOWDIVE_LANGUAGE=en make app` for English.

## Local voice input

Run `make models`, then enable the microphone. Recognition needs no API key. Replies appear as text. The installer verifies Silero VAD and SenseVoice files under `~/.flowdive/models/`. Set `FLOWDIVE_HOME` to choose another data directory.

**Offline model import.** Put `silero_vad.onnx`, `sensevoice/model.int8.onnx` and `sensevoice/tokens.txt` under one directory. Run the command below. Existing destination files are verified before reuse.

```bash
FLOWDIVE_MODEL_SOURCE=/path/to/models .venv/bin/python -m flowdive.components.speech.download --local-only
```

## Enable background work

**Background work** is off by default. `make setup` includes the default runtime. [Enable delegation and compaction](tasks.md) in **Sharing & permissions**. Review [full access](privacy.md) first. Delegates can run commands, use the network and read or write local files. Try the [quote example](workflow.md).
