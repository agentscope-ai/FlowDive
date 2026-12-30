# 本机 WebSocket 协议

排查「点击发出了吗」时，先在同一轮 `turn` 中找到截图请求 `request`，再用截图编号 `frame` 找到动作，最后用动作编号 `id` 找到回执。**一张正式截图最多允许派发一次动作。** 已经发出的动作即使未收到回执，也不能直接重放。

## 建立连接

1. [Swift](../../../macos/FlowDive/Agent/AgentProcess.swift) 启动 `python -m flowdive`，通过子进程环境传入本次启动的 `FLOWDIVE_TOKEN`。
2. [Python](../../../agent/src/flowdive/__main__.py) 监听本机临时端口，就绪后向标准输出写入 `FLOWDIVE_READY <port>`。
3. [客户端](../../../macos/FlowDive/Agent/SessionSocket.swift)使用 `Authorization: Bearer <token>` 连接 `ws://127.0.0.1:<port>/api/session`。控制器同时只接受一个桌面连接，以 `ready` 返回本地会话编号 `session`。

控制、截图和回执用 JSON 文本，音频用二进制。模型请求另走 [HTTP 流式接口](../../../agent/src/flowdive/components/inference/responses.py)。模型密钥和本机连接令牌各有用途，请勿写进样例或日志。

## 跟踪一轮点击

下表示意一次点击后正常完成的消息顺序，省略了中间的 `thinking` 状态。

| 方向 | 消息 | 要核对的字段 |
| --- | --- | --- |
| Swift → Python | `start` | 新的 `turn` 和用户原文 `text`。`model` 固定本轮模型，`slow` 和 `background` 分别控制复核与后台权限。 |
| Python → Swift | `capture` | `turn` 和新的 `request`。 |
| Swift → Python | `frame` | 回传 `turn + request`，附新 UUID `frame`、`width`、`height` 和 Base64 编码的 `jpeg`。失败时改发 `error` 和 `text`。 |
| Python → Swift | `action` | `turn + frame` 指向刚才的画面，`id` 标识本次动作，`action` 内含动词和参数。 |
| Swift → Python | `receipt` | 回传 `turn + id`，附 `outcome`、`text` 和可选的 `reason`。 |
| 双向 | `capture` → `frame` | 重新取图，换新请求和截图编号。可选的 `after_ms` 表示距最近一次已尝试输入的毫秒数。 |
| Python → Swift | `status` | `state=done` 结束本轮。`thinking`、`waiting`、`say` 都保持本轮有效。 |

例如 [Swift 消息定义](../../../macos/FlowDive/Agent/Message.swift)中的 `DispatchGate` 会校验当前轮次、当前帧和未使用过的动作编号。以下两条消息分别是控制器发出的动作和 Swift 返回的回执。

```json
{"type":"action","turn":"t1","frame":"0759e7c6-84f7-486e-a120-82e0ccbafc79","id":"a1","action":{"verb":"click","x":320,"y":224,"button":"left"}}
```

```json
{"type":"receipt","turn":"t1","id":"a1","outcome":"sent","text":"sent"}
```

坐标按截图像素计算，原点在左上角。可选的 `cursor` 给出截图时箭头尖端的位置。画面相同也要分配新帧编号。截图上限为 4 MiB 的 JPEG 和 8,388,608 像素，声明的宽高必须与图片一致。

## 判读回执与控制权

- `sent` 表示系统调用已返回。点击是否生效还要看后续画面。
- `not_run` 表示没有投递。通常暂停。应用名未找到、名称不唯一或指针目标变化时，控制器可以重新取图判断。
- `unknown` 表示尝试过输入，但效果不明。默认暂停，启用 Slow 的活跃轮次可再取图复核。

Swift 为动作设置 22 秒有效期。Python 等待一次截图或回执最多 30 秒。回执超时会暂停，迟到的回执只能结清原动作，重复回执会被忽略。

| 控制消息 | 如何处理 |
| --- | --- |
| `prefill` → `discard` 或 `start` | 语音预读使用独立的 `turn`，暂停后续输入。预读图不能派发动作。丢弃预读后重新核对画面，有效定稿沿用预读编号并正式取图。 |
| `reply` → `status` | `reply.text` 是截至句末的累计预览，界面应替换已有预览。最终 `status.state=ask` 等待用户回答，`say` 之后仍可收到截图请求。 |
| `stop` / `revoke` | 停止或接管使前台失效。撤销共享还会取消后台工作。已发出的系统输入无法撤回。 |
| `task` / `cancel` / `resume` | 用 `session + task` 更新任务卡。取消请求携带 `task`。仅在前台正常完成、仍获授权且空闲时，Mac 才可用新 `turn` 和未读成功交付的 `task` 发起接续。 |
| `history` / `open` / `new` | 查询会话列表、按 `session` 打开历史或新建会话。后两者返回 `ready`，不会重放桌面动作。 |

## 接入麦克风

在同一连接发送带 UUID `stream` 的 `listen`，等同一流返回 `asr` 且 `state=ready` 后发送音频。每包 988 字节，由 28 字节头和 960 字节音频组成。

```text
0–15   stream UUID
16–19  sequence (uint32 BE, starts at 0)
20–27  Unix time (uint64 BE, ms)
28–987 PCM16 LE (16 kHz, mono, 30 ms)
```

关麦发 `mute`，重新开麦更换 `stream`。[音频接收器](../../../agent/src/flowdive/audio.py)忽略旧流。当前流乱序或队列满时停止该流并报告 `asr` 错误。非法包长或不符合[入站定义](../../../agent/src/flowdive/schema/message.py)的 JSON 会让[路由](../../../agent/src/flowdive/routes.py)以 1008 关闭连接。

## 验证协议改动

同步更新两端类型和[共享样例](../../../tests/fixtures/desktop.jsonl)。先跑 Python 消息与音频测试，再在 Mac 上跑离屏联调，检查输入只执行一次、重复回执只登记一次。

```bash
.venv/bin/python -m pytest -q agent/tests/test_desktop.py agent/tests/test_audio.py
.venv/bin/python tests/e2e/native.py
```

[本机协议细节](../../../docs/protocol.md) · [诊断日志](../../../docs/diagnostics.md) · [后台适配](harness.md) · [开发指南](develop.md)
