# 会话、本地备图与压缩

## 本地记录

每个会话保存在 `~/.flowdive/sessions/<session_id>/`。可用 `FLOWDIVE_HOME` 更换数据根目录。对话、操作回执、任务与摘要记录在 `events.jsonl`，获准保留的历史截图位于 `images/`。这些是本地明文数据。不要把工作目录提交到仓库或同步到未经授权的服务。

[会话日志](../agent/src/flowdive/components/session/local.py) 按序号追加。派发桌面操作前先写入动作编号，收到对应回执后记录结果。恢复时保留完整记录，忽略并截去未写完整的末行。中间记录损坏会停止载入。按动作编号分别记录未收到回执的请求。新的回执只能结清同一轮次的对应动作。没有回执时保留结果未知的提示，不自动重放、不阻塞无关操作和历史压缩。详见[动作回执](protocol.md#动作回执)。

重新打开会话只读本地进度。点击继续、重新选屏并发出新指令后，控制器把有效历史和当前画面提交给所选模型。原来的会话编号保留。即使云端没有缓存，也可以从本地记录恢复。

## 预读

语音开口时，Swift 发送 `prefill`。Python 在 Mac 上[准备截图和历史](../agent/src/flowdive/components/foreground/prefill.py)。本句定稿前不会向前台模型发请求或传图。中间稿只更新字幕，临时截图不进入历史。语音无效或用户停止时，控制器丢弃本次准备结果。

预读只整理前面轮次的有效文字，正式请求与预读共用[同一套选图规则](foreground-design.md#fast-每步最多看三张图)。Fast 每步最多附三张本轮截图，已被摘要覆盖或撤销共享的图不会重新加入。旧的观察文字、动作和回执在有效历史中仍按顺序保留。选图不清理磁盘文件，也不裁剪 Slow、委派或压缩使用的材料。

[正式请求](../agent/src/flowdive/components/foreground/turn.py)会重新取图。历史前缀仍一致时可以复用已整理的消息，JPEG 字节完全相同时可以复用已编码的图片。移动鼠标可能改变图中箭头的位置。派发动作始终使用新图的本地编号。模型服务返回缓存用量时，按[推理客户端](../agent/src/flowdive/components/inference/responses.py)记录的 `cached_tokens` 查看命中情况。

## 后台压缩

[默认配置](../agent/src/flowdive/builtin/config/default.yaml)把前台窗口设为 100 万 token。用户允许后台访问后，Fast 用量达到 40 万（40%）就在步骤之间或本轮结束时启动一次异步压缩。截图张数不触发压缩，也不会让前台停下来等。默认后台框架内部的 60 万 token 自动压缩配置与这条规则独立。

**占用率怎么算？** 前台取[Responses API 流式回包](../agent/src/flowdive/components/inference/responses.py)中最近一次有效的 Fast `usage.total_tokens`，除以 `context_window`。输入含系统提示、实际发送的历史、截图等，另加这次模型输出。相邻请求重复发送历史，用量不累加，命中缓存的 token 也占上下文。Slow 和后台任务单独发请求，用量不计入 Fast。例如前后两次返回 39 万、40.1 万，当前就按 40.1% 判断。

**什么时候需要等？** 到下一步观察时，若用量已达 90 万（90%）且摘要还没就绪，前台会等当前压缩结束。没有授权、压缩失败或摘要无法生效时，前台暂停并提示用户。40% 到 90% 之间约有 50 万 token 可供前台继续增长。预留的 10 万是缓冲，无法保证下一次请求一定成功。

用量来自已经完成的请求。尚未发送的截图、文字和下次输出都未计入。回包缺少用量时沿用最近的有效值。重新打开会话、撤销共享或切换摘要后，等下一次 Fast 回包重新计量。图片数量、请求体大小和服务端输入限制可能先于配置的窗口达到上限。

**摘要怎么切换？**

1. 在完整动作之间冻结已提交的前缀。输入包含上一版摘要、之后的对话、回执和相对图片链接。
2. 通过独立的压缩 Wrapper 读取 `history.md`，保存候选 `summary.md`。普通委派的 `manage` 权限不会传给压缩任务。
3. [会话控制器](../agent/src/flowdive/components/foreground/desktop.py)在空闲时或前台步骤之间核对候选摘要。只有原前缀仍一致且授权有效时，才追加生效摘要。之后的事件原样保留，原始记录仍在磁盘上。

[摘要验收](../agent/src/flowdive/components/background/compact.py)限制正文最多 16,384 个字符。[切换测试](../agent/tests/test_desktop.py)检查压缩期间追加的事件能否保留。[阈值测试](../agent/tests/test_compaction.py)用模拟的用量检查 40% 和 90% 两条边界，以及压缩失败、撤销授权和旧摘要失效。摘要仍可能遗漏细节，必要时可回看原始记录。

[Slow 复核](../agent/src/flowdive/components/foreground/review.py)默认保留本轮全部截图，不带更早轮次的图片。即使中途已有新摘要，只要本轮不超过 32 张，仍能从原图核对数据。超过 32 张时优先复用已生效的摘要，同时保留本轮的用户原文和摘要之后的记录。没有覆盖本轮的摘要就保留本轮原图。复核本身不触发压缩。

## 离线验证

从仓库根目录执行，观察缺失回执后的恢复、重复回执、本地备图和摘要切换。

```bash
(cd agent && python -m pytest -q tests/test_desktop.py tests/test_compaction.py -k 'receipt or preview or compaction or reopen')
```
