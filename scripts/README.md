# Record the desktop examples locally

[Run the purchasing examples](../docs/guide/en/examples.md) · [中文快速复跑](#中文快速复跑)

Both recordings use the Mac client's Swift views, session model, process launcher, authenticated WebSocket, input events and Python controller. The test entry point restricts capture and input to the specific fixture. It displays the live window beside the floating bar. These trials do not test the general desktop's display picker, global input, voice or long-session compaction.

### Setup

Use a Mac with macOS 15 or newer for recording, Xcode command line tools with the macOS 15 SDK or newer, Python 3.12, Codex CLI and uv. Microsoft Word is needed for the Word case. FFmpeg is used for export only. Start in the repository root after [setting up the app](../docs/guide/en/start.md). The commands below use `.venv/bin/python` by default. Set `PYTHON` to your interpreter's absolute path to override it.

- `scripts/quotes/launch.sh` builds and opens the normal menu bar app. The recording commands build a separate test entry point. They can run independently of the menu bar app.
- `scripts/quotes/native.sh --smoke` checks input in the disposable form without model requests.
- For live runs, load a private `.env` with `source .env` first. Set `DASHSCOPE_API_KEY` for the real foreground and background requests. Calls can incur charges. Use the standard DashScope endpoints to reproduce the recordings. Only use synthetic data. Window contents and conversation history go to the configured models.

### Record a real Word task

```bash
scripts/word/record.sh
```

This creates a fresh `.docx`, opens it in Word and sends [the request](word/goal.txt) to DeepSeek V4.1 Flash. The instruction explicitly asks for separate steps, delegation, navigation to the end of the document and a save. Codex uses Qwen3.8 Max for the comparison. [Word.swift](word/Word.swift) checks the process and the focused document URL before sending input to Word. It permits one recommendation in the agreed format and one save. It stops on an unexpected action. Keep the test document selected in Word and leave the keyboard alone. The runner needs Screen Recording and Accessibility permissions for Word. It leaves the test file open for inspection.

[document.py](word/document.py) independently reopens the saved file, checks every original paragraph and table value, and recalculates the expected line from the three bids. The winning price is 12 × $42 + $36 = $540. The next bid is 12 × $68 = $816. The difference is $276. In the recorded run the controller reached completion in 25.56 seconds. The full clip includes startup and the final view.

### Record the local purchase form

```bash
scripts/quotes/native.sh
```

[Native.swift](quotes/Native.swift) hosts [desk.html](quotes/desk.html) in WebKit and passes the [task](quotes/goal.txt) through the same live client. The Swift input code sends events only to the local window. The form has no order service. The test reads back the saved fields and counts opens, saves and submission attempts. Passing requires one open, one save, zero submissions, a completed background comparison and a foreground action while the comparison was active.

### Inspect and export

Each invocation prints a new directory under `~/Movies/FlowDive/word/` or `~/Movies/FlowDive/quotes/`. Set `FLOWDIVE_RECORDINGS_DIR` to an absolute path outside the checkout to choose another location. Keep these directories private. They contain the source document or form audit, screenshots, unedited video, model history and logs. Only publish reviewed video exports. Check the video for private data and verify the final audit even if the model reports success.

```bash
# Set RUN to the directory printed by the command above.
scripts/quotes/export.sh "$RUN"
```

The export script checks the test result before producing a silent full-speed MP4, a poster and a 3× GIF in `$RUN/export/`. An optional second argument sets the destination. Exporting into `docs/demo` replaces the corresponding reviewed media. Keep the original run for repeat exports.

### Diagnose the first action

A rejected command does not authorize any part of that response. The initial instruction sometimes produced both a delegation and a click. In three paid first-frame probes, two responses had both lines. The final prompt separates the steps. The sample size is small and future results may differ.

```bash
# Use a native form run only. This sends the first test image to the model again.
.venv/bin/python scripts/quotes/probe.py "$RUN" --count 3
```

The optional browser comparison uses an isolated Google Chrome profile. It does not send native input. Its paid controller test logs rejected command shapes without storing rejected text. Use [the detailed request](quotes/goal-detailed.txt) or [the shorter request](quotes/goal-short.txt) to compare prompt variants.

```bash
.venv/bin/python -m pip install playwright
root="${FLOWDIVE_RECORDINGS_DIR:-$HOME/Movies/FlowDive}/quotes"
export PLAYWRIGHT_BROWSERS_PATH="$root/pw"
.venv/bin/python -m playwright install ffmpeg
.venv/bin/python scripts/quotes/run.py --output "$root/browser-$(date +%s)" --goal goal-detailed.txt
```

### 中文快速复跑

从仓库根目录运行。先按[安装指南](../docs/guide/zh/start.md)准备 Python 环境，安装 Codex CLI、uv 和 Word。录屏要求 macOS 15 及以上。执行 `source .env` 后会使用真实模型并产生费用。

| 目标 | 命令 |
| --- | --- |
| 启动当前 Mac 应用 | `scripts/quotes/launch.sh` |
| 离线验证表单输入 | `scripts/quotes/native.sh --smoke` |
| 新建真实 Word 文档、比价、写入、保存并从磁盘复核 | `scripts/word/record.sh` |
| 在独立采购表中比价并检查未提交 | `scripts/quotes/native.sh` |
| 在本次录屏目录内生成发布素材 | `scripts/quotes/export.sh "$RUN"` |

Word 用例要求终端拥有录屏和辅助功能权限，请保持测试文档在 Word 内被选中。脚本只对测试文件发送允许的按键。两种用例的原始文件保存在 `~/Movies/FlowDive/word/` 和 `~/Movies/FlowDive/quotes/`，终端会打印本次路径。将 `RUN` 设为该路径即可反复导出，无需重新调用模型。临时截图、模型记录和 Word 文件不会随 Git 提交。
