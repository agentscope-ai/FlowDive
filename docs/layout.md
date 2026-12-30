# FlowDive 代码导航

从桌面操作查问题，先看 Mac 有没有授权当前屏幕，再看控制器发了哪条指令，最后核对回执和新截图。[文档目录](index.md)按使用、开发和实验分组。

![Mac 返回截图，模型提出指令，本机核对目标后发送输入，再用新截图验证。](figure/desktop.svg)

## 启动入口

| 位置 | 从哪里启动 | 启动后核对什么 |
| --- | --- | --- |
| macOS | [`make app`](../Makefile) 用 [SwiftPM](../macos/Package.swift) 构建开发包，通过 `FLOWDIVE_PYTHON` 传入 Conda 解释器 | [AgentProcess](../macos/FlowDive/Agent/AgentProcess.swift) 启动 `python -m flowdive`，等候 `FLOWDIVE_READY` |
| 本机 Python | [进程入口](../agent/src/flowdive/__main__.py) 绑定回环地址的空闲端口 | [FlowDive](../agent/src/flowdive/application.py) 装配应用，注册 [`/api/session`](../agent/src/flowdive/routes.py) |
| 百炼 | [前台推理](../agent/src/flowdive/components/inference/bailian.py)和[后台 Codex](delegate.md)共用助手模型、密钥和基础地址 | 检查 `DASHSCOPE_API_KEY` 和本轮选定的模型。自定义基础地址用 `FLOWDIVE_INFERENCE_URL` |

Mac 开发包使用外部解释器，依赖版本统一在 [agent/pyproject.toml](../agent/pyproject.toml) 维护。[server](../server/README.md) 保留早期 H20 和 vLLM 实验，启动应用无需部署 Linux 服务。

## 追踪一次输入

以 `type:"FlowDive"` 为例。下表的每一行都能单独定位一次失败。

| 步骤 | 代码入口 | 核对内容 |
| --- | --- | --- |
| 1. 选屏 | [浮条状态](../macos/FlowDive/Agent/SessionModel.swift) · [画面与坐标](../macos/FlowDive/Desktop/Screen.swift) | 启动时未共享屏幕。用户选屏后，Swift 才能返回该显示器的 JPEG 和画面 ID。 |
| 2. 请求动作 | [会话控制器](../agent/src/flowdive/components/foreground/desktop.py) · [单轮调度](../agent/src/flowdive/components/foreground/turn.py) | 语音开口时只在本机[备图](../agent/src/flowdive/components/foreground/prefill.py)。定稿或提交文字后，将有效历史和当前图像发给百炼。 |
| 3. 生成 | [百炼客户端](../agent/src/flowdive/components/inference/bailian.py) · [复核](../agent/src/flowdive/components/foreground/review.py) | Fast 每次生成一步。结束、重复动作等情况交给 Slow 复核。两者共用本轮模型，只有 Fast 能提出可执行指令。 |
| 4. 解析 | [指令解析器](../agent/src/flowdive/components/foreground/commands.py) · [动作类型](../agent/src/flowdive/schema/action.py) | 解析完整的一行，生成结构化动作。派发前记录动作 ID。 |
| 5. 本机执行 | [执行器](../macos/FlowDive/Desktop/ActionExecutor.swift) · [窗口和焦点](../macos/FlowDive/Desktop/Window.swift) · [键鼠](../macos/FlowDive/Desktop/Input.swift) | 核对当前轮次、画面、目标和选区。接管、过期或焦点变化都会影响执行。 |
| 6. 确认 | [本机消息](../agent/src/flowdive/schema/message.py) · [事件日志](../agent/src/flowdive/components/session/local.py) | 同一动作只结算一次。`sent` 说明输入已发出，后续截图才能确认文本是否出现。 |

要复现这条路径，看[离屏联调](../tests/e2e/native.py)。协议字段见[本机连接](protocol.md)，复核时机见[前台设计](foreground-design.md#何时交给-slow)。

## 语音、接管与恢复

- [SpeechController](../macos/FlowDive/Speech/SpeechController.swift) 管理[采音](../macos/FlowDive/Speech/Audio.swift)和[播报](../macos/FlowDive/Speech/TTS.swift)。默认经[本机音频通道](../agent/src/flowdive/audio.py)送入 [Silero 和 SenseVoice](../agent/src/flowdive/components/speech/local.py)，也可选 [Swift 直连百炼识别](../macos/FlowDive/Speech/ASR.swift)。用户再开口时，Mac 先暂停播报和动作，详见[语音插话](protocol.md#语音插话)。
- [SessionSocket](../macos/FlowDive/Agent/SessionSocket.swift) 传输本机消息。用 [Swift 类型](../macos/FlowDive/Agent/Message.swift) 和[共享样例](../tests/fixtures/desktop.jsonl)核对编号。断线后需要重新授权。
- [本机权限](macos.md)控制屏幕和输入。检查应用名、网址和文件打开逻辑时看 [OpenTarget](../macos/FlowDive/Desktop/Open.swift)。

## 组件和 Job

[默认配置](../agent/src/flowdive/builtin/config/default.yaml)选择 `foreground`、`inference`、`speech`、`session` 和 `background` 五个应用组件。应用从 `reme_app` 引入框架，运行时可直接 `from flowdive import FlowDive`。实时画面与回执通过 WebSocket 交给常驻前台组件。下列 Job 处理查询和后台工具调用。对外 MCP 已关闭。

| Job | 使用方 | 数据边界 |
| --- | --- | --- |
| [history](../agent/src/flowdive/steps/session.py) | 本机会话列表和详情查询 | 从当前工作区读取已保存的会话 |
| [read_material](../agent/src/flowdive/steps/read_material.py) | 普通委派、历史压缩 | 读取本次授权的 [history.md 和附件](../agent/src/flowdive/components/session/snapshot.py) |
| [manage](../agent/src/flowdive/steps/manage.py) | 普通委派 | 只管理同一会话中的其他活动委派。按[用户意图](../agent/src/flowdive/components/background/intent.py)和版本核对目标 |

两个后台工具均为 `expose: false`。[Codex 组件](../agent/src/flowdive/components/background/codex.py)通过 `injected_job_kwargs` 绑定执行身份。修改交付格式时分别看[委派验收](../agent/src/flowdive/components/background/delegate.py)和[摘要验收](../agent/src/flowdive/components/background/compact.py)。

## 数据与验证

- 会话根目录默认为 `~/.flowdive/sessions/`，可通过 `FLOWDIVE_HOME` 更改数据根目录。查历史看[事件与截图](session.md)，查某次工作看[任务目录](delegate.md#文件交接)。
- 日志默认写入 `~/Library/Logs/FlowDive/`。按[诊断说明](diagnostics.md)追踪一次请求。
- [控制器测试](../agent/tests/)覆盖语音、解析、打断、交付与恢复。[Swift 测试](../macos/FlowDiveTests/)覆盖焦点、授权和停止边界。真机验证见[联调记录](live-validation.md)。
