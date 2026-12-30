# 运行第一个任务

先用文字和一份空白文稿验证操作流程。这个步骤不需要麦克风、GPU 或 Codex CLI。

## 检查安装

准备 macOS 14 或更高版本、Git、Python 3.12 和 Swift 5.10 或更高版本。先检查 `swift --version` 与 `python3.12 --version`。缺少 Swift 时先安装 Xcode 命令行工具。

```bash
git clone https://github.com/agentscope-ai/FlowDive.git
cd FlowDive
python3.12 -m venv .venv
make setup
make check
make test
```

首次安装需要联网下载依赖。测试用模拟回复验证 Python 控制器、可选服务插件和 Swift 应用之间的通信，不需要付费推理。执行 `make build` 可单独构建 `macos/.build/FlowDive.app`。通过 `make app` 启动应用时，命令会传入当前项目的 Python 路径。

## 先试文字输入

1. 如果还没有 `.env`，复制[环境变量示例](../../../.env.example)到 `.env`，填写 `DASHSCOPE_API_KEY`。密钥只保存在本机。默认语言为中文，切换英文可设 `FLOWDIVE_LANGUAGE=en`。云端请求可能产生费用。
2. 运行下方命令。启动后，菜单栏会出现飞鸟图标。
3. 在「文本编辑」中新建空白文稿。先移走待共享屏幕上的敏感窗口。
4. 点击飞鸟开始会话，选择屏幕，点击浮条中间，输入 **指出文件菜单的位置**。观察是否出现短暂的圆圈。可按 **Esc** 停止前台操作。
5. 完成后在显示器菜单中关闭共享。

```bash
source .env
make app
```

在尝试点击或打字前，先阅读[共享权限说明](privacy.md)。浮条收在屏幕右边时也能从菜单栏操作。

在「共享与权限」中选择「助手模型」。桌面操作、复核、委派和历史压缩共用这个模型，默认是 DeepSeek（`deepseek-v4.1-flash-1214`）。切换从下一条指令生效，进行中的任务沿用原模型。

## 可选能力

- **本地语音**。执行 `make models` 后开启麦克风。安装器校验 Silero VAD 和 SenseVoice 文件，默认位置是 `~/.flowdive/models/`。可用 `FLOWDIVE_HOME` 修改数据目录。
- **离线导入模型**。将 `silero_vad.onnx`、`sensevoice/model.int8.onnx` 和 `sensevoice/tokens.txt` 放在同一根目录下，执行下方命令。复用已有文件时也会校验内容。
- **云端语音**。选择百炼识别后，麦克风音频会流式发送给百炼。语音播报独立控制，默认关闭。
- **后台工作**。安装 Codex CLI，检查 `codex --version`，在「共享与权限」开启后台任务。委派任务可自动执行命令、联网和读写本机文件，请先查看[权限说明](privacy.md)。Codex 与前台共用百炼密钥和基础地址。可以尝试[比价示例](workflow.md)。

```bash
FLOWDIVE_MODEL_SOURCE=/path/to/models .venv/bin/python -m flowdive.components.speech.download --local-only
```

## 常见问题

| 现象 | 先检查什么 |
| --- | --- |
| 菜单栏应用无法启动本地服务 | 在仓库根目录执行 `make setup`，再用 `make app` 启动。 |
| 无法选择屏幕 | 为当前版本的应用授权屏幕录制，重启后重新选屏。 |
| 无法点击或输入 | 核对辅助功能授权范围，确认焦点在目标文档内。 |
| 模型报错 | 检查当前终端是否已加载密钥，账号能否调用所选模型。修改 `.env` 后需要重启。 |

报告问题时只保留出错步骤和错误码。先按[反馈说明](../../../SECURITY.md)移除敏感信息。
