# 运行第一个任务

**先用文字试一次，只需一把百炼 API Key。** 准备 macOS 14+、Git、Python 3.12 和带 Swift 5.10+ 的 Xcode 命令行工具。不需要 GPU，也不用打开麦克风或后台权限。

## 1. 安装

```bash
git clone https://github.com/agentscope-ai/FlowDive.git
cd FlowDive
python3.12 -m venv .venv
make setup
```

安装依赖时需要联网。可以用 `swift --version` 和 `python3.12 --version` 检查环境。Makefile 会自动使用项目的 `.venv`，无需手动激活。

## 2. 填写 .env

```bash
cp -n .env.example .env
open -e .env
```

在 `export FLOWDIVE_API_KEY=` 的等号后粘贴百炼密钥，保存并关闭文件。[示例](../../../.env.example)里的 `FLOWDIVE_BASE_URL` 已指向百炼，`FLOWDIVE_MODEL` 默认为 `deepseek-v4.1-flash-1214`。已有的 `.env` 会保留。

## 3. 启动

```bash
source .env && make app
```

菜单栏出现飞鸟图标后，保持终端运行。打开「文本编辑」新建空白文稿，把私人窗口移出要共享的屏幕。点击飞鸟开始会话，选择一块屏幕，按提示授予录屏和辅助功能权限。

**试一句“指出文件菜单的位置”。** 点击浮条中间输入这句话，看看菜单旁是否出现一个短暂的圆圈。按 **Esc** 可停止前台操作，试完在显示器菜单关闭共享。

共享后，FlowDive 能自动点击和输入。截图、指令和相关历史会发给所选模型服务，调用可能收费。[查看数据与权限](privacy.md)

下次启动时，在项目目录里重复第 3 步即可。若只想检查安装，可以在第 1 步完成后运行 `make check` 和 `make test`，两者都不需要付费模型。单独运行 `make build` 会生成 `macos/.build/FlowDive.app`。

## 模型配置

前后台只使用 OpenAI Responses API。桌面操作、复核、后台委派和历史压缩共用三个字段。默认只需填写密钥。

| 字段 | 默认行为 |
| --- | --- |
| `FLOWDIVE_API_KEY` | 填写模型服务的密钥。使用免鉴权的本机回环服务时可留空。 |
| `FLOWDIVE_BASE_URL` | 默认 `https://dashscope.aliyuncs.com/compatible-mode/v1`。只填写 HTTP(S) 地址和 API 路径，省略 `/responses`、凭据、查询参数和片段。 |
| `FLOWDIVE_MODEL` | 默认 `deepseek-v4.1-flash-1214`。填写的模型 ID 优先于 Mac 上保存的选择。留空可在「共享与权限」切换模型。 |

自定义服务需要支持图片输入、流式回复和思考强度设置。使用复核还需要 JSON 输出，后台任务需要工具调用。修改后重新执行 `source .env` 并重启。默认使用中文，英文界面可用 `FLOWDIVE_LANGUAGE=en make app` 启动。

## 可选能力

- **本地语音**。执行 `make models` 后开启麦克风。语音识别无需密钥，回复以文字显示。安装器校验 Silero VAD 和 SenseVoice 文件，默认位置是 `~/.flowdive/models/`。可用 `FLOWDIVE_HOME` 修改数据目录。
- **离线导入模型**。将 `silero_vad.onnx`、`sensevoice/model.int8.onnx` 和 `sensevoice/tokens.txt` 放在同一根目录下，执行下方命令。复用已有文件时也会校验内容。
- **后台工作**默认关闭。`make setup` 已安装后台框架的依赖，按需在「共享与权限」中[开启委派和压缩](tasks.md)。普通委派可执行命令、联网和读写本机文件，使用前请查看[权限说明](privacy.md)。可以从[比价示例](workflow.md)开始。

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
