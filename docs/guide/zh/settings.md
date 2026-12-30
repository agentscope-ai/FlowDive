# 模型与可选功能

## 模型配置

前后台只使用 OpenAI Responses API。桌面操作、复核、后台委派和历史压缩共用三个字段。默认只需填写密钥。

| 字段 | 默认行为 |
| --- | --- |
| `FLOWDIVE_API_KEY` | 填写模型服务的密钥。使用免鉴权的本机回环服务时可留空。 |
| `FLOWDIVE_BASE_URL` | 默认 `https://dashscope.aliyuncs.com/compatible-mode/v1`。只填写 HTTP(S) 地址和 API 路径，省略 `/responses`、凭据、查询参数和片段。 |
| `FLOWDIVE_MODEL` | 默认 `deepseek-v4.1-flash-1214`。填写的模型 ID 优先于 Mac 上保存的选择。留空可在「共享与权限」切换模型。 |

自定义服务需要支持图片输入、流式回复和思考强度设置。使用复核还需要 JSON 输出，后台任务需要工具调用。修改后重新执行 `source .env` 并重启。默认使用中文，英文界面可用 `FLOWDIVE_LANGUAGE=en make app` 启动。

## 本地语音

执行 `make models` 后开启麦克风。语音识别无需密钥，回复以文字显示。安装器校验 Silero VAD 和 SenseVoice 文件，默认位置是 `~/.flowdive/models/`。可用 `FLOWDIVE_HOME` 修改数据目录。

**离线导入模型**。将 `silero_vad.onnx`、`sensevoice/model.int8.onnx` 和 `sensevoice/tokens.txt` 放在同一根目录下，执行下方命令。复用已有文件时也会校验内容。

```bash
FLOWDIVE_MODEL_SOURCE=/path/to/models .venv/bin/python -m flowdive.components.speech.download --local-only
```

## 启用后台任务

**后台工作**默认关闭。`make setup` 已安装后台框架的依赖，按需在「共享与权限」中[开启委派和压缩](tasks.md)。普通委派可执行命令、联网和读写本机文件，使用前请查看[权限说明](privacy.md)。可以从[比价示例](workflow.md)开始。
