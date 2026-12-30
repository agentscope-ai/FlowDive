# 相比 FlashCUA，FlowDive 值得优先验证的改进

对照 [FlashCUA Live Qwen4 bba0ce4](https://github.com/Pranjal2041/FlashCUA/tree/bba0ce4593de616bc4b44231046a24102bcc8a03/live)。本文是优化建议。[H20 对照](prefix.md)使用 FlowDive 同一份代码，没有在相同硬件上运行 FlashCUA。硬件、权重精度、上下文窗口和网络条件均会影响延迟。

**交互侧优先验证连续换图和语音打断。** 在同一台 H20 的四帧测试中，64 token 匹配加一次独立历史预读，把累计预读从 839.70 ms 降到 640.66 ms。正式回复首段文字几乎没有变化。这组结果支持优先减少重复计算，是否能让用户更早看到正确动作还需单独验证。

## 博客的七项技术与我们的课题

CMU 的[原文](https://cmu-l3.github.io/blog/2026/flashcua/)重点展示如何把现成视觉语言模型接入快速的桌面循环。文章强调多种既有方法的系统整合。下表链接到原文各节，最后一列对应 [FlowDive 研究编号](research.md)。

| 原文主题 | 已有方法 | FlowDive 应补的验证 |
|---|---|---|
| [推理内核](https://cmu-l3.github.io/blog/2026/flashcua/#efficient-kernels) | 低精度权重、融合内核、推测解码 | 04、05。分别测短动作与长文本，在 H20 上核对精度、实际延迟和成本 |
| [动作表示](https://cmu-l3.github.io/blog/2026/flashcua/#efficient-output-representation) | RIL 精简命令 | 04、11。比较短指令长度、解析错误和首次执行正确率 |
| [网络](https://cmu-l3.github.io/blog/2026/flashcua/#efficient-networking) | 差分图像、H.265、QUIC 长连接和就近部署 | 08。先测 HTTP 复用，分开评估编码、协议和地理距离 |
| [跨轮流水线](https://cmu-l3.github.io/blog/2026/flashcua/#pipelining) | 采集、传输、推理和执行相互重叠 | 06、09。分别测一次完整反应和连续动作间隔，判断旧帧能否及时作废 |
| [流式动作](https://cmu-l3.github.io/blog/2026/flashcua/#streaming-actions) | 生成期间逐步输入文字 | 07、09。验证焦点变化、截断和打断，完整校验仍是首版基线 |
| [提前压缩](https://cmu-l3.github.io/blog/2026/flashcua/#ahead-of-time-compaction) | 趁空闲缩小历史截图并预读候选前缀 | 01、02、13。比较任务摘要加证据图与缩图对长期记忆、停顿和成本的影响 |
| [行为提示](https://cmu-l3.github.io/blog/2026/flashcua/#behavior-prompting) | 告知动作后经过的时间，减少界面未更新时的重试 | 10、11、12。用 Mac 的窗口回执、用户改口和任务版本判断旧结果是否仍有效 |

### 哪些数字可以比较

原文报告 Qwen4-35B-A3B 在单张 B300 上解码约 1,019 token/s、预读约 100K token/s、服务端首 token 44.7 ms、单轮约 100 ms。[四模型结果](https://cmu-l3.github.io/blog/2026/flashcua/#results-models)还包括 Muse、Inkling 和 DeepSeek。每个目标都依赖上次点击的 [Aim Trainer](https://cmu-l3.github.io/blog/2026/flashcua/#results-reaction) 中，Qwen4 平均每个目标 219 ms。[OSWorld-50](https://cmu-l3.github.io/blog/2026/flashcua/#results-cuaspeedrun) 平均得分 75.8%，通过 37/50，单任务中位时间 6.36 秒。平均得分与通过比例是不同指标。

FlowDive 的 [H20 合成数据](h20.md)记录服务器回环地址的首段可见文字，未覆盖浏览器渲染、Mac 采集、外部网络和真实点击。只有相同起止事件才能放在同一张图中作速度比较。原文将语音留在主评测之外，FlowDive 将其纳入[独立语音实验](voice-actions.md)。其中的 778 ms 从最后有声帧算到离屏按钮回调，包含识别和跨机网络，不能直接与上表速度比较。

### 未来方向与边界

[作者提出的五个后续方向](https://cmu-l3.github.io/blog/2026/flashcua/#whats-next)包括音视频联合模型、减少视觉输入计算、真实交互训练环境、按长度与时间优化推理、学习式缓存与历史压缩。FlowDive 先在现有模型上测量调度和行为收益，保留百炼流式语音与前后台分工。模型训练和更换多模态架构暂列后续选项。

[作者列出的限制](https://cmu-l3.github.io/blog/2026/flashcua/#limitations)涉及准确率、部署成本、坐标和模型适配。我们的优先问题是用户改口后能否阻止旧动作、长任务能否可靠恢复、每个成功任务要消耗多少资源。验证方法见[实验设计](evaluation.md)，展示方式见[博客提纲](blog-plan.md)。

## 第一优先级，每次换图少算一次历史

FlashCUA 的 [主循环](https://github.com/Pranjal2041/FlashCUA/blob/bba0ce4593de616bc4b44231046a24102bcc8a03/live/session.py#L317-L385) 会保留最新等待帧，空闲时预读最新画面。[ahead 和 shrink_ahead](https://github.com/Pranjal2041/FlashCUA/blob/bba0ce4593de616bc4b44231046a24102bcc8a03/live/session.py#L544-L567) 已能为历史和缩略图准备前缀，按最近的空闲时间选择时机。[Qwen4 启动配置](https://github.com/Pranjal2041/FlashCUA/blob/bba0ce4593de616bc4b44231046a24102bcc8a03/v1/modal_v1.py#L24-L42) 也已启用 64 token 匹配。单独采用上述机制只算追平。

FlowDive 可以利用 Mac 已知的语音起止、动作回执、历史版本和共享范围，**按实际可节省的等待时间选择预读方式**。重点测试把独立历史预读扩展到滚动、窗口动画和连续换图。当前服务接口可直接支持这组实验，自动选择策略仍需在 Mac 实现。

| 场景 | 建议的 Mac 决策 | 验证方式 |
|---|---|---|
| 滚动、切窗口，画面连续变 | 历史未变且后面可能要反复看图时，按需做一次 history_end。只在稳定或语音接近结束时提交最新图 | 记录历史预读本身的成本、后续命中量、最终未使用帧数 |
| 稳定画面，用户开始说话 | 如果该图已预读，复用当前工作。有充足时间再做 image_end，时间紧则只做视觉编码 | 从最后一个有声帧计到首个正确动作，报告中位数和 P95 |
| 定稿时图还未登记 | 直接把最新图内联到正式请求，让旧图失去执行资格 | 记录旧图误操作、重复上传和旧预读造成的排队时间 |
| 摘要切换、会话恢复 | 以摘要版本和最后事件号标识候选前缀，空闲时预读。前台有新输入就暂停补算，切换前追平增量 | 记录切换时重算的 token、首动作延迟、遗漏或重复执行的任务 |

判断是否值得单独算一次历史时，比较“历史预读耗时”和“后续每次换图预计省下的时间 × 预计可复用次数”。第一次换图仍然要付出预读成本。不能只从单张静态截图推导出全局策略。历史版本、授权范围、最后有效事件、模型或模板改变后都需要重新判断。

## 第二优先级，保障用户刚开口时的响应

FlashCUA 在 [prime](https://github.com/Pranjal2041/FlashCUA/blob/bba0ce4593de616bc4b44231046a24102bcc8a03/live/session.py#L416-L422) 中等待该次预读结束。FlowDive 的两个 HTTP 请求可以分开提交，允许 Mac 在新指令到达时中止过期预读。共享 GPU 仍可能有排队和竞争，不能由异步接口推断已经做到抢占。

测试同一帧和不同帧两种情况。在预读开始后 0、30、60、120 ms 发出指令，比较等预读完成、并发发正式请求、取消过期预读三种策略。应该保留同帧仍被正式生成需要的工作，先取消与旧目标或旧画面关联的工作。统计用户打断到本机停止、服务端取消、首个正确动作三段时间，并确认迟到事件没有触发桌面动作。

[FlowDive 内部对照](overlap.md)已测五档预读提前量和四档生成打断时机。取消能减少旧内容，但在图尾预读已运行 60 ms 时，旧流很快结束并未带来同等幅度的新动作加速。尚无同条件的 FlashCUA 性能排名。

## 第三优先级，让长任务能恢复且不重复执行

FlashCUA Live 默认窗口 131,072，提供[分批缩图和历史折叠](https://github.com/Pranjal2041/FlashCUA/blob/bba0ce4593de616bc4b44231046a24102bcc8a03/live/README.md#L141-L152)。FlowDive 可以把“已做完什么、哪些动作待确认、哪些限制仍有效”持久化在 Mac，摘要只辅助推理。用 40% 边界前后的同一组多步骤任务，对照缩图、摘要加关键图、保留全部历史三个版本。比较恢复后第一步是否正确、约束遗漏率、重复提交次数和冷恢复耗时。接近百万 token 的重复文本仅验证窗口和缓存，无法替代这组任务。[首轮长图文回放](context-switch.md)已经对照完整历史和摘要加关键图，另测预读对旧会话的干扰。尚无 FlashCUA 缩图的同机对照。

## 推理服务还有两个可以独立验证的方向

1. **把按需预读拆成可取消的小段。** 历史重建可能持续几十秒。先用现有 history_end 测一整次和按完整轮次分段两组。在相同进度插入正式请求，比较抢占延迟、总重算量和完整请求体字节数。若反复提交整段历史抵消收益，再考虑支持按历史版本追加增量。FlashCUA 的缩图预读已有分组策略，改进目标是按本机交互剩余时间决定分段大小。
2. **按真实画面变化测量视觉计算的浪费。** FlashCUA 已实现[引擎内部图像数据差分](https://github.com/Pranjal2041/FlashCUA/blob/bba0ce4593de616bc4b44231046a24102bcc8a03/live/vllm.patch#L5005-L5044)。FlowDive 可以先在 Mac 判断哪些帧值得提交，让服务器少处理滚动过程中立即过期的中间帧。对相同的滚动、光标闪动、短暂弹窗和菜单出现序列，记录上传字节、视觉编码次数、最终被正式请求使用的比例和漏掉关键画面的次数。静止画面可以复用内容。动作后的确认必须来自新采集，不能把上一帧当作操作成功的证据。

## 工程边界和公平对照

要重做 FlowDive 侧的对照，先固定[启动脚本](../serve.sh)里的匹配粒度，再核对[回放脚本](../bench/replay.py)发送的预读模式。[四帧对照](prefix.md)记录计算时间，[跨机记录](mac-wire.md)还计入传图和排队，两者的起点不同。

- **已有工程优势**。本次固定版本通过端点插件和 Worker 扩展即可启用，停用插件已回归原生接口。未覆盖上游源码。Worker 仍使用内部方法，版本变化时按[升级步骤](upgrade.md)重验。
- **当前还落后的地方**。FlashCUA [直接传 token IDs 和图片占位](https://github.com/Pranjal2041/FlashCUA/blob/bba0ce4593de616bc4b44231046a24102bcc8a03/live/backends/vllm.py#L206-L239)。FlowDive 每轮仍会传完整有效消息并重新渲染。[单卡实验](latency.md)发现，接近百万 token 时重复处理一条很长的文本就占约 200 ms。实验插件可复用相同文本段的 token。下一步要在短消息和多张截图上核对收益，再单独评估按已确认的历史版本发送增量，失配时回退为全量请求。
- **公平对照**。在同一 H20、模型、精度、帧序列、语音时间戳和动作脚本下，先复现上游的最新帧合并、空闲 prime 和历史 ahead 规则，再只替换调度策略。若只移植了规则，报告中标明这一点。正确动作率和误操作优先，其次比较最后一个有声帧到首个正确动作的 P50/P95、GPU 忙碌时间及无效预读率。服务器首段文字和预读墙钟时间均无法替代这些指标。
