# 本机连接与动作回执

Swift 启动 `reme` 环境的 `python -m flowdive`，通过子进程环境传入本次启动的 `FLOWDIVE_TOKEN`。Python 监听 `127.0.0.1` 的临时端口，就绪时输出 `FLOWDIVE_READY <port>`。Swift 用 Bearer 令牌连接 `/api/session`，同一时间只接入一个桌面客户端。

这条 WebSocket 用 **JSON 文本消息**传递控制、截图和回执，用**二进制消息**传递[本地识别的麦克风音频](#本地语音识别)。[Python 路由](../agent/src/flowdive/routes.py)校验[入站消息](../agent/src/flowdive/schema/message.py)，字段与 [Swift 消息](../macos/FlowDive/Agent/Message.swift)对应。Python 另用 [HTTP SSE](../agent/src/flowdive/components/inference/bailian.py) 请求百炼的 `/chat/completions`，连接超时 8 秒，读取超时 60 秒。

## 编号怎样配对

| 字段 | 生命周期 |
| --- | --- |
| `session` | 一份本地历史，恢复会话时沿用 |
| `stream` | 一次开麦的识别流，可包含多句话，重新开麦或切换识别方式后更换 |
| `turn` | 一轮正式指令或语音预读。有效定稿沿用预读编号，后续改口另起一轮 |
| `request` | 一次截图请求，以 `turn + request` 配对 `frame` 或 `error` |
| `frame` | 每次截图的 UUID，内容相同也换新值 |
| `id` | 一次桌面动作，以 `turn + id` 结算回执 |

每次模型请求另有独立的 `X-Request-Id`。排查时按事件名区分截图、动作和模型请求，见[诊断日志](diagnostics.md)。

## 一轮桌面操作

| 方向 | 消息 | 内容 |
| --- | --- | --- |
| Python → Swift | `ready` | 本地会话 `session` 和可选历史进度 `text` |
| Swift → Python | `prefill` / `discard` | 开口时以独立 `turn` 暂停前台派发并在本机预读，过滤语气词或疑似回声时撤销该预读 |
| Swift → Python | `resume` | 新的 `turn` 和已交付任务的 `task`。只用于空闲时接续，不附加新的用户指令 |
| Swift → Python | `start` | `turn`、用户原文 `text`、后台授权 `background`、模型 `model` 和额外复核开关 `slow` |
| Python → Swift | `capture` | `turn`、`request`。预读、正式观察、复核都用这条消息 |
| Swift → Python | `frame` / `error` | 原样返回 `turn`、`request`。成功附 `frame`、`width`、`height`、Base64 `jpeg` 和可选 `cursor`、`after_ms`，失败附 `text` |
| Python → Swift | `action` | `turn`、`frame`、`id`、结构化 `action`。一帧最多派发一次 |
| Swift → Python | `receipt` | `turn`、`id`、`outcome`、`text` 和可选 `reason` |
| Python → Swift | `speech` | `say` 或 `ask` 的分句预览，含 `turn`、`state` 和截至当前句末的累计 `text` |
| Python → Swift | `status` | `turn`、`state`、`text`。`thinking`、`waiting`、`say` 保持本轮有效。`waiting` 带等待的 `task`，`done` 可以带本次推理期间刚交付、尚未读到的 `task` |

```json
{"type":"start","turn":"t1","text":"输入 FlowDive","background":false,"slow":false,"model":"deepseek-v4.1-flash-1214"}
```

`slow` 默认为 `false`，只使用 Fast 执行前台任务。用户在 Mac 开启「额外复核（Slow）」后，下一条指令携带 `slow: true`，后台权限独立控制。

`model` 默认 `deepseek-v4.1-flash-1214`，也可选 `qwen4-max` 或 `qwen3.8-max`。每次 `start` 固定本轮模型，Fast、Slow 和本轮新发起的 Codex 委派与压缩共用它。切换「助手模型」从下一次 `start` 生效，已运行的任务沿用原模型。`background` 控制本次会话的普通委派和只读压缩。开启后，普通委派可使用 Codex 原生工具和完整访问权限。

每张截图按共享屏的像素计数。鼠标在共享屏内时，Mac 在 JPEG 上绘制 80% 大小的系统箭头，`"cursor":{"x":600,"y":591}` 表示箭头尖端。Python 在首图的 `[screen]` 或后续 `[observation]` 第一行末尾追加 ` · cursor 600,591`。鼠标在屏外或无法采样时省略箭头和坐标。窗口与焦点信息留在 Mac 上做[执行前检查](macos.md#执行动作前的检查)。

Python 保留 `[user]` 原话。在每条请求的 `[screen]` 第二行写入一次[首帧操作提示](interaction-design.md#4-fast-执行slow-复核)，后续 `[observation]` 不重复追加。Mac 发送的帧格式不变。

## 动作回执

| `outcome` | 本机证据 | 当前轮次的后续处理 |
| --- | --- | --- |
| `not_run` | 没有投递，例如焦点变化、缺少权限或动作过期 | 通常暂停。应用名查找失败（`app_not_found`、`app_ambiguous`）或同窗口指针目标变化（`target_changed`）时，重新取图让 Fast [判断下一步](commands.md#打开应用)。连续两次目标变化则暂停 |
| `sent` | 系统调用已返回，或标注完成 | 取新图检查效果。`show` 标注成功即结束 |
| `unknown` | 已尝试投递，效果不明，例如拖动途中被打断 | 默认暂停。启用复核的活跃轮次取新图交给 Slow，已停止轮次只补记原回执 |

`after_ms` 从本轮最近一次 `sent` 或 `unknown` 动作返回算到采集当前画面。Mac 用单调时钟和样本时间戳，时间戳无效时用取图完成时刻，不含 JPEG 编码和传输时间。`wait` 不重置起点。预读和本轮首次操作前省略该字段。

[Python 控制器](../agent/src/flowdive/components/foreground/desktop.py)每次等待截图或回执最多 30 秒。[Swift 执行器](../macos/FlowDive/Agent/SessionModel.swift)从收到动作起给出 22 秒有效期。重复回执只登记一次，迟到回执只能结清原动作。回执超时会暂停，重连时保留未知结果，不自动重放。

## 完成前的最后一帧

默认由 Fast 根据动作后的新图决定是否结束。`done` 直接完成，`say` 显示完回答后发送 `done`，都不再调用模型。

**启用额外复核时**，例如输入 FlowDive 时，Fast 看首图，发 `type:"FlowDive"`。Swift 输入一次。Fast 看操作后的第二张图，提出 `done`。Python 用 `status.state=thinking` 和「正在核对」提示用户，再让 Slow 检查证据。Slow 无权操作桌面，详见[复核规则](commands.md#完成与复核)。

开启复核且 Fast 先给出回答时，Python 发送 `status.state=say`。Mac 保留回答，继续接受同一轮的取图请求。若 Slow 发现遗漏，Python 发送 `thinking` 并重新取图。若确认完成，Python 发送 `done`，浮条显示完成图标并保留答案。

Slow 首次复核给出 `complete` 后，[调度器](../agent/src/flowdive/components/foreground/turn.py)再发一次 `capture`。若第三张图的 JPEG 字节和 `cursor` 与提交复核的画面相同，且复核期间没有本轮委派的新结果，就直接返回最终状态，无需第四次模型调用。若有变化，Slow 按新证据再复核一次。第二次不再为 `complete` 额外抓图。若又有相关任务交付，或插话恢复检查发现画面仍有变化，则 `hold`。

这项比较只检查两次采样间画面是否相同。光标闪烁、时钟跳动或鼠标移动都可能触发重查。静态截图也无法证明后台保存、网络提交或音频播放成功。

## 本地语音识别

默认由 [Swift 采音](../macos/FlowDive/Speech/LocalSpeech.swift)，[Python 接收](../agent/src/flowdive/audio.py)，在 Mac 上用 Silero VAD 和 SenseVoice 识别，默认静音 300 ms 断句。原始音频不写入会话。选择百炼识别时，Swift 直接连接百炼，默认静音 400 ms，麦克风音频不再经过 Python。

1. Swift 发送 `{"type":"listen","stream":"…"}`。Python 准备模型，返回 `{"type":"asr","stream":"…","state":"ready"}`。Swift 核对当前流后开始采集。
2. Swift 每次发送 988 字节二进制消息，格式见下表。Python 忽略旧流音频，当前流序号中断或接收队列满时停止该流并返回 `asr` 错误。消息长度非法会关闭连接。
3. Python 用 `asr` 事件返回 `started`、`partial`、`final`、`discarded`、`unconfirmed` 或 `error`，识别文字和错误说明在 `text` 中。Swift 只接受当前流事件，临时稿只用于字幕。
4. 关麦或切出本地时发送 `{"type":"mute","stream":"…"}`。切换识别方式保留会话与播报队列，旧音频不补发。

| 字节偏移 | 长度 | 内容 |
| --- | --- | --- |
| 0 | 16 | 当前流 UUID 原始字节 |
| 16 | 4 | 大端无符号序号，从 0 开始递增 |
| 20 | 8 | 大端无符号 Unix 毫秒，按 Mac 采音回调时间估算该片起点 |
| 28 | 960 | 30 ms、16 kHz、单声道、小端有符号 PCM16，共 480 个采样点 |

## 语音插话

本地和百炼识别共用可恢复的暂停流程。用户开口时，Swift 暂停播报与键鼠，再发 `prefill`。Python 在本机准备历史消息并取预读图。旧推理可以继续，新的模型请求等有效定稿后才发。预读帧没有动作权限，正式轮次仍要重新截图。

- 明确的停止指令优先。Swift 将定稿或未定稿文字与播报进度附近的短片段比对，疑似回声触发 `discard`，保留原任务和播放队列。只在开口时取最近 500 ms 内确认播放的句子，按已播时长估计匹配范围。追问时只过滤开头 1.2 秒内的句首短语，避免用户重复选项时被当成回声。
- 本地 SenseVoice 定稿标为 `Sing`、语言标为 `nospeech`，或标为 `BGM` 且无文字时，Python 发 `discarded`，不附转写内容。Swift 结束本次预读并恢复原任务。带有文字的 `BGM` 仍需经过语音输入过滤，以保留音乐中的口令。普通语音解码为空仍走 `unconfirmed`。
- 独立语气词通常也触发 `discard`。完整 `ask` 后的「嗯」可以作为回答。旧决策恢复前，Python 重新取图比较 JPEG 和 `cursor`，画面改变就重新判断。
- 有效补充沿用预读编号发 `start`，保留已提交的对话，替换旧决策。即使前一轮首图尚未返回，上一句文字也会保留。
- 明确停止或用户接管时，Swift 使待执行动作和预读失效。识别未定稿且未匹配到疑似回声时，也按停止处理。已发送的输入无法撤回，长文本和拖动会中止后续输入并释放按下的鼠标。

## 流式回答

**[语音播报](macos.md#语音播报)默认关闭。** Swift 单独保存这个开关，麦克风状态不决定是否播报。Python 仍然发送文字事件。开启后，无论指令来自键盘还是语音，Swift 都可以把回复文字送到百炼 TTS。关闭后立即停播。

`say` 和 `ask` 都可以分句预览。Swift 对每条回答单独去重，`speech` 只播新增部分，完整的 `status` 补齐尾句并结束这条回答的 TTS 输入。`status.state=ask` 结束本轮，等待用户回答。`status.state=say` 后仅在开启 Slow 时继续复核，`done` 不重播或打断回答。

插话期间新音频仍可入队。过滤语气词或疑似回声后先处理暂存的最终状态，再恢复仍在等待的播报。新指令、停止或任务失败会清空旧队列。回复已显示一部分后才开启播报时，Swift 会跳过剩余片段，避免只读出半句话。

## 中断、后台和恢复

- `stop` 使当前前台失效，已委派的后台工作可以继续。`revoke` 同时取消后台工作，当前会话重新共享时不再附带撤销前的旧图。
- 普通任务完成后，Python 先追加一次结果，再发送任务卡。前台正在操作时，下一次 Fast 调用会读到结果。若结果在最后一次推理期间到达，`done` 会带上未读的任务编号。
- Mac 只在本轮正常完成、仍共享屏幕且允许后台任务时发 `resume`。用户接管、停止、正在输入、打开面板或查看历史时不自动操作。Python 核对该会话确有未读的成功交付，重新取图并交给 Fast。此前的用户指令仍是权限来源，交付文本只提供材料。
- `task` 用 `session`、`task`、`state`、`text` 更新任务卡。`cancel` 携带任务编号申请取消，`cancelling` 表示请求已提交。
- `history` 返回会话列表。`open` 携带会话 ID，`new` 新建会话，二者均返回 `ready`。打开历史不触发输入。断线时 Swift 关闭共享，新连接拒绝上次的动作。

[原生联调测试](../tests/e2e/native.py)用真实 Swift 客户端、Python 子进程和本机模拟的百炼 SSE 服务，验证离屏文本框只写入一次、重复回执去重和静态画面的三次截图。
