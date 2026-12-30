# Mac 联调协议

[服务入口](../README.md) · [可运行的 HTTP 示例](../smoke.py) · [接口实现](../flowdive_vllm/plugin.py)

本页记录 H20 插件和历史 Mac 客户端的约定。当前桌面版使用[Responses API 客户端](../../agent/src/flowdive/components/inference/responses.py)，可用上方 HTTP 示例单独验证插件。

## 最短流程

1. Mac 在新建或恢复会话时生成 `scope_id`。会话 ID 可长期保持，重新共享屏幕时必须换新的范围 ID。
2. 可选预读。稳定截图调用一次 `POST /observe`。读到 `frame_registered` 即可引用，`completed` 表示计算结束。不要把观察回执当作动作。
3. 用户定稿时向 `POST /v1/chat/completions` 发送完整有效历史和“本轮图片、用户原话”。图片未登记时内联同一张 JPEG。只要用户打断，Mac 先让旧动作失效，再发取消请求。
4. 结束共享调用 `DELETE /scopes/{scope_id}`。重启后所有图片引用都需按授权恢复。模型结果不构成执行授权。

![同一会话和共享范围内登记画面，复用图片，校验输出。](figure/frame.svg)

## Mac 连接与传图

[跨机实测](mac-wire.md)建议使用一个持久 HTTP/1.1 连接池，初始上限四条。保持旧流、观察、最新生成和取消可并发。用户打断时先在 Mac 作废旧动作，并行提交新请求和取消。正常 SSE 收到 `[DONE]` 后尽快读完 HTTP 响应再归还连接。不要让取消等待旧流结束。

1280 × 736 合成界面可先用 JPEG 质量 75。稳定图片提前 `/observe`，已经登记就引用。若用户先说完且画面仍有效，允许正式请求内联相同图片 ID 和完全相同的 JPEG 字节，换新请求 ID。画面已经变化就重新取图。HTTP 连接数和 JPEG 质量是客户端联调参数。

历史实验中的 Mac 客户端按 `session + scope` 保存已知图片，在同一帧 ID 的内容摘要也匹配时才省略字节。遇到 `409 frame_missing`，若原范围仍有效，清空本地引用并用完整内容重试一次。

## 请求头

| 名称 | 要求 |
|---|---|
| `Authorization` | 所有业务请求使用 `Bearer <VLLM_API_KEY>`。原生 `/health` 可无令牌探活 |
| `X-FD-Session` | 前台请求必填，UUID |
| `X-FD-Scope` | 前台请求必填，UUID，和会话一起决定图片是否可读 |
| `X-Request-Id` | POST 必填，每个物理请求使用新的 UUID，取消和清理使用路径参数 |
| `Content-Length` | POST 必填，上限 16 MiB，由客户端库生成。暂不支持 chunked 上传 |

普通 OpenAI 客户端省略两个 `X-FD-*` 头即可走原生聊天接口，无 FlowDive 图片引用和取消语义。`GET /v1/models` 获取模型名和上下文上限。独立 Codex 客户端的 `/v1/responses` 未做改动。

下面两段 JSON 构成一次连续请求。生成一对会话和范围 ID 并保持不变。给两次 POST 各自生成新的请求 ID。第一段是表单里的 `meta`，另附一张 JPEG。第二段复用第一段的 `frame_id`。

## POST /observe

`multipart/form-data` 里有一份 `meta` JSON 和可选的 `frame` JPEG。首次提交某帧时附上 JPEG。上传只接受 `image/jpeg`，每张最多 4 MiB、8,388,608 像素。元数据的 `model` 固定为 `Qwen4-35B-A3B-FP8`。`reason` 可选 `idle`、`speech`、`resume`、`compact`，首版不据此变更调度优先级。

| `prefill` | 其他字段 | 计算 |
|---|---|---|
| `none` | 必填 `frame_id` UUID 和 JPEG，省略 messages、reasoning_effort | 只做视觉编码，语言 token 统计为空 |
| `image_end` | 必填 `frame_id`、以 system 开头的 `messages` 和 `reasoning_effort="none"`。已登记可省 JPEG | 在历史后追加只含本轮截图的 user 消息，算到图片结束标记 |
| `history_end` | 同样的 messages 和 reasoning_effort，省略 frame_id 和 JPEG | 预读历史或压缩候选，保留历史图片，不追加空 user 消息 |

```json
{
  "model": "Qwen4-35B-A3B-FP8",
  "prefill": "image_end",
  "frame_id": "3aa7d58d-cc31-42fc-a27f-a0ee6d92c659",
  "reason": "speech",
  "reasoning_effort": "none",
  "messages": [{"role":"system","content":"只回答矩形的颜色。"}]
}
```

SSE 成功序列为 `frame_registered`（历史预读省略）、`completed`、`[DONE]`。登记事件含 `request_id, frame_id, width, height, reused`。这里的 reused 仅表示图片还在登记表中。完成事件含 `request_id, prefill, prefix_tokens, cached_tokens, vision_source, elapsed_ms`。缓存计数对应本次预读开始时。`none` 的视觉结果为 `computed` 或 `ready`，`image_end` 无独立视觉统计。`queue_ms` 和 `vision_wait_ms` 未测时为 null。耗时从流开始计算，排除上传和 JPEG 校验。

## POST /v1/chat/completions

Content-Type 为 `application/json`。图片块的 `uuid` 始终使用外部 frame_id。未登记时把 null 替换为 `{"url":"data:image/jpeg;base64,<数据>"}`。正式请求和预读都最多接收 32 个图片块，仍受实际模型窗口约束。`image_end` 为本轮画面留一个位置，历史最多 31 张图。`history_end` 可保留 32 张。前台不接受外部 URL、路径、工具和模板覆盖。

```json
{
  "model": "Qwen4-35B-A3B-FP8",
  "messages": [
    {"role":"system","content":"只回答矩形的颜色。"},
    {"role":"user","content":[
      {"type":"image_url","image_url":null,"uuid":"3aa7d58d-cc31-42fc-a27f-a0ee6d92c659"},
      {"type":"text","text":"这是什么颜色？"}
    ]}
  ],
  "stream": true,
  "stream_options": {"include_usage":true},
  "reasoning_effort": "none",
  "temperature": 0,
  "max_tokens": 32,
  "n": 1
}
```

`max_tokens` 为 1–4096，`n` 只能为 1。读取 SSE 的 `choices[].delta.content`、结束原因和最后的 `usage.prompt_tokens_details.cached_tokens`。缺失计数记未知。流中出现 error、被中断、输出截断或目标已失效时不执行动作。流开始前以 HTTP 错误码和 `error.code` 返回失败，开始后可能直接收到错误事件或断流。

## 控制与回收

| 路径或状态 | 行为 |
|---|---|
| `DELETE /requests/{request_id}` | 只撤销对应会话及范围内的请求。202 表示已受理，200 表示 cancelled 或 finished，未知或范围不符返回 404。已提交 GPU 的单个算子可能继续跑完 |
| `DELETE /scopes/{scope_id}` | 路径和头一致时清空引用、取消该范围工作、撤回尚未移交的视觉特征，返回 204。此操作不清空共享 KV，不承诺物理显存擦除 |
| 400、401、403、413、415、422 | 修正字段、凭据、图片大小、类型或边界问题。禁止静默裁剪历史 |
| 409 frame_missing | 原范围仍有效时才重发原图，换新请求 ID |
| 409 frame_conflict / duplicate_request | 禁止同号换图或重复生成。换画面必须换图片 ID |
| 410 scope_closed | 旧授权已失效。不得自动恢复共享 |
| 429 observe_busy / scope_capacity | 每会话仅允许一条在途观察。Mac 保留最新候选，回收已结束的范围 |

图片登记表最多 128 项且总 data URL 长度最多 64 MiB，闲置 5 分钟后回收。内容摘要最多 65,536 项，防止逐出后同号换图。单次请求记录保留 10 分钟，闲置范围 1 小时后回收，关闭标记保留 24 小时，后台每 30 秒清理。客户端不得重用请求 ID 和已关闭范围。GPU 预编码暂存上限两张，每张特征不超过 64 MiB，30 秒过期，下一次使用时检查。原生编码缓存和 KV 由 vLLM 负责。

## 实验与现行接口

以下研究共用前面的接口。预读策略、草稿动作和分段方式由实验客户端选择，不能据此推断当前 Mac 版本已开启这些策略。

[自适应预读实验](adaptive.md)比较了直接、仅编码、图尾预读和自动选择。Mac 可在画面连续变化时合并更新，空闲后再选择 `none` 或 `image_end`。模型匹配粒度与图片长度须按部署校准。实验客户端的连接池空闲过期时间取 3 秒，低于本次服务端的 5 秒，尚未单独验证断线原因。

[停说后补读实验](last-frame.md)仍沿用现有接口。Mac 最多补一次，若画面随后改变就使旧引用失效。收到定稿不等观察流结束。即使图片登记回执尚未返回，也能按上文约定内联同版本图片。连续换位可能令额外预读全部过期，当前仅作为实验选项。

### 语音候选实验

默认保留定稿后生成。[语音中间稿实验](voice-draft.md)复用同一个聊天接口，候选只存在 Mac 本地的待核对状态。实验按原有接口发起推理，不增加新的服务端字段。中间稿不能直接授权点击。定稿变化、画面过期或用户再次开口都可以使候选失效。

### 连续操作的候选指令

[四步离屏实测](pipeline.md)中，画面已经出现、上一步效果已核实、任务目标已确定时，可在应用短暂不能接收输入的空档提前发正式聊天请求。普通 `/observe` 只做预读，不生成可执行动作。Mac 等正常结束、应用允许输入且当前画面、窗口、焦点、授权仍有效后再派发。目标变化立即作废候选，旧回答不能进入有效历史。没有等待窗口时直接带图提问。

### 候选历史的分段预读

[H20 对照](prefill-yield.md)建议客户端在空闲时用 `prefill=history_end`、`reason=compact` 串行提交逐步增长的完整前缀。每段在完整轮次结束，每次使用新请求 ID。用户开口时停发下一段，正式请求立即使用当前有效历史。已失效的候选可按请求 ID 撤销。恢复时保留全部新事件，是否额外预读由客户端决定。接口只返回已完成请求的实际计数。

[连续打断实验](resume-prefill.md)只在超长纯文本的预读副本里临时截短最后一条 user 文本。下次请求带上更长前缀，最后恢复完整轮次。不得将临时前缀写回正式历史。这个做法只验证了固定模板和合成文本，未新增服务端参数。
