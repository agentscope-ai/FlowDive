# FlowDive roadmap

## Foreground decisions

[中文实验记录](#desktop-experiments) · [实机验收清单](#实机验收清单) · [Validation results](docs/live-validation.md)

**Next up — which screenshots should Fast keep when reading a document?** We have five open design questions and [three checks to run](#device-and-performance-checks). The [five engineering risks](#open-engineering-risks) below have their own priority order.

| Order | Question | What to verify |
| --- | --- | --- |
| 1 | [Which pages should Fast retain?](docs/live-validation.md#翻页取数和漏答) | Fast currently keeps up to three screenshots. In 24 reading tasks, it answered without paging back 6 times with three images, 15 with four, and 24 with all available images. Test longer documents and check whether older views cause repeated actions. |
| 2 | [When should Fast retry a click?](docs/live-validation.md#移位后的连续纠错) | After a miss, locate the target again. After a successful click, avoid toggling playback back or repeating a double-click. Cover focused controls and partial text selections. |
| 3 | [Can Fast carry the right values across apps?](docs/live-validation.md#跨应用填值和保存) | Keep source windows read-only. Fill the actual project name in PowerPoint and compute the difference between 4:12 and 4:00 as 12 seconds. |
| 4 | [What proves a save succeeded?](docs/live-validation.md#保留真实-office-画面的复核) | Verify the content and saved state in Office. Stop once verified, even if the active window changes. A dispatched shortcut alone proves only that input was sent. |
| 5 | [When should Fast answer, wait, or continue?](docs/live-validation.md#回答后继续跨应用操作) | Avoid reporting a blocker while work can continue. Distinguish a screen refresh from a registered background task. Measure how long review adds to a simple answer without losing follow-up actions. |

**Decided — [Slow checks replies in the current turn](docs/live-validation.md#本轮答复复核上线前验证).** When the user asks for an answer, the reviewer checks what Fast actually told the user after the latest request. A previous reply or a value visible on screen cannot satisfy that request. Action-only requests can finish without a reply. Both language prompts use this rule.

## Device and performance checks

- [ ] **Voice.** Test [playback and interruption](docs/live-validation.md#回声与播报开关复测) with headphones and speakers. Check for false interruptions, echo, and accidental turns that add screenshots to history.
- [ ] **Multiple displays.** Share only the built-in display and [open Spotlight](docs/live-validation.md#聚焦未出现在共享屏时) on the other display. Verify that FlowDive stops before typing and keeps the sharing scope unchanged.
- [ ] **Preview and caching.** Compare static screens, animations, and app switches. Measure [local preview and image reuse](docs/session.md#预读) separately from [provider cache hits](docs/live-validation.md#连续请求与缓存). Report time to the first correct action.

## Open engineering risks

These five findings are listed in suggested priority order. P0 issues can lead to incorrect desktop actions or lost instructions. P1 issues affect recovery, reuse of completed work, and storage.

The findings come from a review of the local working tree and simulations with model responses, desktop input, and file operations replaced by test doubles. The changes below are proposals.

### 1. P0 · Recheck decisions when background results arrive

A foreground decision can become outdated while the model is responding. In a simulation, the agent saw a quote of 999. Task D1 corrected it to 1,254 before the response arrived, but the controller still dispatched `type:"999"`. The final review also missed a failure from a task started in an earlier turn.

**Proposed change.** Record which task results the model saw. Before dispatching an action or reporting completion, check for new results that affect the decision, including results from earlier turns. If the decision is stale, discard it and reconsider with the new evidence.

- [ ] The quote correction prevents the old value from reaching the Mac.
- [ ] A relevant failure during review triggers another check. An unrelated task finishing does not interrupt the current action.

See [foreground decisions and review](agent/src/flowdive/components/foreground/turn.py) and [background result delivery](agent/src/flowdive/components/foreground/desktop.py).

### 2. P0 · Preserve user instructions when replacing history

A completed Codex response can contain a failure message. In a simulation, “I could not read history.md” became the active summary. The next foreground request lost “Only fill in the draft. Do not submit.” The original words remained in the local journal.

**Proposed change.** Require a structured summary that identifies the history it covers and reports missing material. Preserve the active request and binding restrictions verbatim outside the summary. Keep the old context active if validation fails.

- [ ] Refusals, incomplete reads, and summaries for the wrong history leave the active context unchanged.
- [ ] After a valid switch, the foreground still sees the user's exact restrictions and every event that arrived during compaction, in order and without duplicates.

See [summary validation](agent/src/flowdive/components/background/compact.py), [summary commit](agent/src/flowdive/components/foreground/desktop.py), and [visible history](agent/src/flowdive/components/session/local.py).

### 3. P1 · Recover when a reopened session exceeds the context limit

The controller starts a reopened session with no token measurement. If the provider rejects the first request for excessive context, it may return no usage. In a simulation, two consecutive requests failed and neither started compaction.

**Proposed change.** Save the last measured usage with the model and history boundary it describes. Treat it as an estimate on restore. An explicit context-limit error should trigger one authorized compaction attempt even without a usage report. Retry only after the context changes.

- [ ] A reopened session can recover from a first-request overflow without losing the user's new instruction.
- [ ] If access is missing or compaction fails, pause with a clear recovery option. Never loop on the same oversized request.

See [context thresholds](agent/src/flowdive/builtin/config/default.yaml), [provider errors and usage](agent/src/flowdive/components/inference/bailian.py), and [session recovery](agent/src/flowdive/components/foreground/desktop.py).

### 4. P1 · Let follow-up tasks read the exact document they need

D1 can save a full draft in `artifact.md`. A later D2 asked to translate paragraph three receives the brief and a relative link. The linked file is missing from D2's snapshot, so D2 cannot read the paragraph.

**Proposed change.** Identify each deliverable by session, task, and revision. Include the requested version in the next authorized snapshot under a stable, read-only `materials/` path. Keep the brief in foreground context.

- [ ] D2 can quote and translate paragraph three even when the brief omits that text.
- [ ] Two drafts named `artifact.md` remain distinguishable. A later revision cannot change D2's input or expose another session's files.

See [document delivery](agent/src/flowdive/components/background/delegate.py), [snapshot export](agent/src/flowdive/components/session/snapshot.py), and [material access](agent/src/flowdive/steps/read_material.py).

### 5. P1 · Share screenshot storage across snapshots

Each export copies the visible screenshots into a new directory. Ten simulated exports of the same 501 screenshots issued 5,010 file-copy calls. Repeated compaction failures can create more copies. Actual disk usage still needs measurement.

**Proposed change.** Keep one immutable copy of each screenshot in the session. Give each snapshot a list of the images it may read. Reuse those files across tasks, revisions, and compaction attempts. Clean up failed exports without removing files still in use.

- [ ] Exporting the same 501 screenshots ten times stores only one set of image data. Measure disk usage as well as copy calls.
- [ ] Retrying, cancelling, or removing one snapshot leaves the others readable. Revoked access cannot be restored by following an old reference.

See [snapshot export](agent/src/flowdive/components/session/snapshot.py), [task revisions](agent/src/flowdive/components/background/delegate.py), and [session storage](agent/src/flowdive/components/session/local.py).

## Desktop experiments

[前台讨论](#foreground-decisions) · [专项验证](#device-and-performance-checks) · [工程风险](#open-engineering-risks) · [开源准备清单](docs/open-source-todo.md)

[复杂桌面任务](#topic-1--复杂桌面任务) · [跨应用操作](#topic-2--跨应用任务怎样更快开始操作) · [实机验收清单](#实机验收清单) · [参考实现](#参考实现与取舍) · [复盘依据](#复盘依据)

**2026-12-30 更新**。当前 Mac 版本直连百炼。新版[离屏复测](docs/live-validation.md#百炼前台与本地语音)中，默认模型在小图标用例中文通过 10/10，英文通过 9/10。英文“Pause the music”曾选中 (640, 715)，目标中心为 (640, 754)，偏差 39 像素。语音播报现默认关闭。[回声与播报开关复测](docs/live-validation.md#回声与播报开关复测)已完成日志回放和合成语音联调，真实设备上的回声仍待验收。

2026-12-29 11:35:11–11:38:42，北京时间。范围为本次启动、辅助功能授权、QQ 音乐和 Word 语音操作，直到应用退出。会话前缀 `3d8988fe`，Mac 进程 `32023`，本机 Python 进程 `32040`。下文用轮次编号前六位定位日志，时间均为本地时间。

**先处理误操作和意外中断，再验证预读收益。** QQ 音乐已打开，暂停按钮确实变成播放按钮。Word 只到确认页，未执行启动。H20 完成了多次预读，正式首图复用为 **0/17**。

### Topic 1 · 复杂桌面任务

2026-12-30。操作范围已采用方案 A，仅调整前台提示词。Topic 1.1 已改调度并实测，保存确认仍待解决。Topic 1.2 待讨论。初始数据来自[相同截图和指令的对照回放](docs/live-validation.md#操作范围提示词对照)，每次只生成下一步，没有实际点击或写入。

#### Topic 1.1 · 算出了结果，却没继续操作

- [x] 解决首步回答后提前结束。用户要求从 Word 读数、计算通过率、更新并保存 PPT。会话 `9ee51b6b` 第 1 帧，新版 3 次都答出了 85%，没有切到 PPT。其中一次还预告了下一步。旧调度在尚未派发桌面动作时收到 `say` 会直接结束本轮。
- **复核时机对照** 比较始终复核与按需复核。固定首次输出为 `say`、`say` 加 `done` 或 `escalate`，用模拟模型和离线执行器跑两种模式共 6 组。前两种输出只有 `always` 进入 Slow，主动升级在两种模式下都进入 Slow。模拟 Slow 要求继续后，Fast 都收到了下一步计划。此实验只验证调度路径。
- **已采用** [前台调度](agent/src/flowdive/components/foreground/turn.py#L65)显示并记录一次 `say`，Slow 检查整条请求，确认完成才提交 `done`。缺少操作时 Fast 在同一轮重新看图，`ask` 仍停下等用户回复。
- **[实测结果](docs/live-validation.md#回答后继续跨应用操作)** 纯问答 3/3 只答 85%。要求更新 PPT 的回放 12/12 都在回答后继续，其中 6 次复用旧回答。两种顺序的真实指令都写入并保存了「青屿计划 · 通过率 85%」。标题保留，源 Word 文件哈希不变。
- [ ] **保存后的收尾**。第一轮重复保存并尝试关窗，临时测试程序拦截了关窗。调整复核提示后第二轮只保存一次，复核中前台切换导致测试停止。重放末帧三次，Slow 两次判完成、一次不确定。仍需验证助手能自行结束，且不能仅凭发送快捷键认定保存成功。
- [ ] **过早汇报阻碍**。第二轮首句让用户先切窗口，随后自行激活了 PowerPoint。回答先显示可能使用户误以为需要介入。两版缩短的 Fast 提示均未稳定改善，未采用。

#### Topic 1.2 · 跨应用计算时长差不稳定

- [ ] 会话 `7971a023` 中，QQ 音乐第 1 帧显示总时长 04:12，Word 第 5 个事件显示上限 4 分钟。实机曾正确保存「超时12秒」。固定到第 17 个事件重放，旧版和新版均仅 1/3 正确，新版另外两次为「超时48秒」和「剩余48秒」。
- **已核对** Fast 写入前有两张来源图。当时用[复核选图逻辑](agent/src/flowdive/components/foreground/review.py#L19)重建保存后的输入，旧版 Slow 只保留第 1、21、25 个事件的图片，缺少 Word 上限。这会影响事后核对，无法解释 Fast 首次算错的原因。
- **复核输入对照** 把同一条轨迹的 7 张原图按顺序装入共享上下文，离线截取复核请求，图片事件为 1、5、9、13、17、21、25。短任务可先对比复用本轮已共享图片与现有三图策略，分别测复核纠错率、延迟和用量。该对照未调用模型，无法据此判断计算准确率。
- **建议先试** 分别测试看图读数、给定相同数字计算、从原始画面生成待写文本。计算前统一单位，检查差值方向。比较三组结果后，再决定是否需要在写入前调用 Slow。
- **验收** 在 4 分钟上限下，03:48、04:00、04:12 分别得到剩余 12 秒、恰好达标、超时 12 秒。核对输入前的结果和最终保存的 PPT，复核时应能看到两个原始数值。

### Topic 2 · 跨应用任务怎样更快开始操作

- **已定** [Fast 直接起步](docs/interaction-design.md#4-fast-执行slow-复核)，复杂任务也不等待 Slow 做整体规划。Topic 1.1 解决了回答后能否继续，这里关注第一步能否直接做对。
- **现象** [Word → PPT 复测](docs/live-validation.md#回答后继续跨应用操作)中，排除固定旧回答的 6 轮，另外 6 轮 Fast 首步都选了 `say`。两次真机从提交到发出 `open` 分别为 5.67 和 14.07 秒，其中回答后的 Slow 复核占 3.76 和 11.75 秒。Mac 从发出打开请求到返回回执只用 0.34 和 0.22 秒，窗口是否就绪还要看新图。
- [x] **A 首帧提示** [同图同任务回放](docs/live-validation.md#跨应用首帧提示对照)中，中文跨应用首步直接打开目标应用的次数，DeepSeek 从 1/18 提升到 18/18，Qwen3.8-Max 从 5/18 提升到 14/18。两者在 Word → PPT 都达到 12/12。
- [ ] **只读来源与坐标** Qwen3.8-Max 在 QQ 音乐 → Word 的 3 次回放都发出了点击指令。播放键首帧也出现了两种坐标。继续用同一组截图验证如何保留来源只读、稳定按像素定位，再用临时文件核实跨应用修改和保存。
- [ ] **复核延迟** Qwen3.8-Max 只问通过率时，3 次均在 1 秒内显示答案，完成状态在 5.55–53.93 秒后才出现（均从提交计时）。单独评估纯问答复核，保留 Topic 1.1 的漏做检查。

#### Topic 2.1 · 跨应用写入时漏填真实值

- **已核对** [三版同场复测](docs/live-validation.md#方案-a-三版同场复测)中，当前 A 的 6 次 Word → PPT 连续回放有 1 次生成「项目名称 · 通过率 85%」。按会话 `6ab20ccd` 的回放步骤重建写入前的 3 份模型输入，序列化消息的 SHA-256 前缀均为 `7788d402bb804d`，都含 Word 原图和两张 PPT 图。原图清楚显示「青屿计划」，2 次填对、1 次漏填。该样本可以排除构造消息时丢图，尚不能确定模型漏填的原因。
- [x] **A 已实现** 只改中英文前台系统提示词中 `type` 的说明，区分原样输入和按格式填值。首帧提示和复核时机不变，不增加模型调用。
- [x] **[固定写入步骤对照](docs/live-validation.md#跨应用模板填值)** 模板完整匹配从 8/18 升到 16/18，原样照抄均为 6/6。两版都曾尝试写入缺少负责人姓名的半行内容。
- [ ] **连续任务仍有漏填** Word → PPT 回放仍为 5/6，失败轮把「项目名称」照抄进正文。已单独验证下方纠错步骤，仍需从出错到保存的连续实测。

#### Topic 2.2 · Slow 能否发现错误并让 Fast 改对

- [x] **[真实 API 回放](docs/live-validation.md#slow-复核与-fast-纠错)** 72 次 Slow、68 次 Fast。Word → PPT 三种方案都能区分漏填与原样输入。三应用中，原版和只加强提示均缺少 Word 上限。C 保留本轮全部图片，D 在原版上补回切换前的 Word 图，两组都 3/3 纠正 48 秒、3/3 确认正确的 12 秒。
- [x] **[C 方案已实现](docs/live-validation.md#c-方案落地复测)** 每轮保留原始来源图，复核提示只说明目标、差错与正确值。Fast 根据最新画面定位。受控复核 15/15，三应用受控组中位耗时 4.43 秒。长任务超过 32 张图时优先复用已有摘要，费用待测。
- [ ] **保存确认** 正确写入后明确展示已保存，6 次 Fast 都没有再次保存。真实 Office 原图仍有 3/6 次初次复核无法确认保存结果。

#### Topic 2.3 · 目标移位后如何重新定位

- [x] **[相同纠错意见，改变目标位置](docs/live-validation.md#目标位置发生变化)** 再看原位置时 6/6 指向副标题中心。移位后时长副标题 3/3 正确，项目名称 3/3 偏高 42 像素。Slow 的 6 条纠错意见都未提供坐标。
- [x] **[Fast 旧图范围对照](docs/live-validation.md#fast-旧图范围对照)** 96 个结果。A 保留全部有效图，B 只保留每次 `open` 前的最后一图和最新图。移位定位 A 为 10/18、B 为 17/18，原位均为 6/6。首次填值 A 为 11/12、B 为 7/12。没有修改运行逻辑。
- [x] **[最多 2、3、4 张图对照](docs/live-validation.md#fast-最多保留几张截图)** 129 次真实 API 响应。按时间补图，首次填值分别为 3/12、7/12、7/12。优先保留 `open` 前的画面，3 张和 4 张分别为 10/12、9/12，移位定位均为 17/18。只测单步，未改运行逻辑。
- [x] **[三图连续回放](docs/live-validation.md#fast-三图连续回放)** 本地 Fast 和语音预读共用选图逻辑。三图、全图各 5/6 按预期填值并发出保存指令。配对请求输入减少 15.6%。移位后首步命中分别为 4/6、2/6，按预期改对并发出保存分别为 1/6、2/6。没有运行真实键鼠。
- [ ] **重复双击** 三图组在三应用纠错时 3/3 命中移位后的目标，但随后又双击同一位置。验证部分选中、全选、已聚焦三种状态，区分意外重复和合理重试。

#### Topic 2.4 · 同一文档翻页后漏答

- [x] **已复现** 到第 4 页后询问第 2 页的编号。全图 3/3 直接答对，三图 3/3 回翻，两次翻页触发 Slow 后仅 1/3 真正答复。另两次没有 `say` 却返回 `complete`。
- [x] **[翻页取数对照](docs/live-validation.md#翻页取数和漏答)** 4、6、8 页共 24 个样例，允许一次格式纠正，三图、四图、全图无需回翻答对分别为 6、15、24 个。四图仍会丢掉更早的页。
- [x] **[复核提示对照](docs/live-validation.md#slow-能否分清看过和答过)** 原版 14/18，候选 B 18/18。原版把上轮答复当成本轮已答 3 次。八页三图配 B 的连续回查答对 5/6，1 次复核输出无效。
- [x] **[已采用 B](docs/live-validation.md#本轮答复复核上线前验证)** 中英文 Slow 提示要求核对最近一次用户请求之后的 `say`。纯操作无需答复。Fast 选图和复核时机不变。
- [ ] **下一项讨论** 连续阅读时如何保留中间页，同时避免旧画面影响下一次操作。Fast 当前仍最多保留三图。

#### Topic 2.5 · 一句话委派后台并操作前台

- [x] **[真实模型对照](docs/live-validation.md#任务委派与前台并行)** 分两次说可以并行。合并成一句时，旧提示 3 次都在登记前因指令格式报错。隔离副本只改中文 Fast 提示，3 次都先登记、再输入、等结果，最终代号与后台交付物一致。
- [x] **[统一模型与提示复测](docs/live-validation.md#前后台共用-deepseek)** 助手模型默认 DeepSeek，操作、复核、新委派和压缩共用本轮选择。中英文 Fast 都要求先单独输出 `delegate`，看到登记回执再做下一步。中文 3 次、英文 1 次均成功。
- [ ] **[取消延迟](docs/live-validation.md#取消同一类后台任务)** 文字取消约 12 秒，直接发送任务卡取消事件约 6 毫秒。评估如何缩短明确指定任务编号时的等待。

### 实机验收清单

第 1–5 项及 6.1、6.3、6.4、7 已完成针对性验证。7.1 和 7.2 记录此前版本的聚焦测试，7.3 记录当前版本的内屏实测和回放。6.2 耳机真人插话已跑通，安静播报仍有意外中断。每项单独复测，默认用模拟桌面，真实点击和启动应用单独验收。

#### P0 · 操作意图与执行回执

- [x] **1. 语气词不能独立触发桌面操作。**

  17 次正式提交中 7 次只有「嗯」。`cc5d69` 在「提高音量」报错后单凭「嗯」生成了 `click:765,595`。Mac 开始处理，随后用户接管，实际点击结果未知。另外 3 次「嗯」生成相同的问候。在语音定稿进入任务前处理独立语气词。区分回答明确追问、普通口头停顿和明确指令。

  **方案 B** [Mac 语音判断](macos/FlowDive/Agent/Message.swift#L132)采用整句匹配。只对语音定稿过滤独立语气词，完整 `ask` 后保留一次简短回答。

  **离线验收** [语音测试](macos/FlowDiveTests/SpeechBoundaryTests.swift)及接管测试共 8 项通过。按原顺序回放 17 条定稿，7 条「嗯」都没有提交，另外 10 条保持原文。另测连续 7 次「嗯」、「嗯，打开 Word」、「停」、提问中途、完整提问、接管后的迟到定稿。未发送真实桌面动作。

- [x] **2. 新一段声音不能直接丢掉上一条任务。**

  原先「打开 Word」后 158 毫秒再次开口，旧推理被取消，之后的确认卡也被下一段声音清掉。现已分开处理暂停和取消。[Mac](macos/FlowDive/Agent/SessionModel.swift#L78) 先暂停播报和操作并独立预读，[Python](agent/src/flowdive/components/foreground/desktop.py#L159) 保留原推理。语气词只撤销预读，恢复前核对画面。有效补充沿用会话，替换尚未执行的旧决策。未定稿、明确停止和用户接管都会停止前台任务。详见[插话协议](docs/protocol.md#语音插话)。

  **离线验收** 通过 27 项 Python 测试和 24 项 Swift 测试，覆盖 [Word 时序](agent/tests/test_desktop.py#L791)、[本机暂停](macos/FlowDiveTests/SoftPauseTests.swift)和[本机 WebSocket 联调](macos/FlowDiveTests/ContractTests.swift)。回放 17 条定稿，7 条独立语气词未提交。模拟 Word 场景覆盖画面变化、首图未回时补充、迟到的预读错误、未确认点击后再说「是」、动作过期。未使用物理麦克风或真实启动 Word。

- [x] **3. 桌面动作自动执行，回执按动作编号分别记录。**

  原先一次点击未收到回执，后续打开 Word 也会弹出确认卡。模型主动重试时，旧逻辑还会把重复输入标为「上次操作结果未知」。现已移除 Mac 确认卡、按键和终端特例、Python 的确认标志和重复画面拦截。用户目标明确就直接执行。共享范围、目标检查、过期和接管保护仍然生效。

  [Mac 执行](macos/FlowDive/Agent/SessionModel.swift#L565)返回 `not_run`、`sent` 或 `unknown`，新截图附操作结束到开始取图的毫秒数。[Python 会话](agent/src/flowdive/components/session/local.py#L46)按轮次和动作编号匹配回执。迟到的回执只更新原动作。缺少回执时不重放，不阻塞其他指令。见[动作回执](docs/protocol.md#动作回执)。

  **离线验收** 33 项 Python 和 31 项 Swift 测试通过，含[旧点击后打开 Word](agent/tests/test_desktop.py#L291)、暂停与接管、迟到和重复回执、离屏文本框联调。另用模拟执行器验证回车、粘贴、退出、输入和打开 Word 均直接派发，未在实际桌面执行这些动作。

- [ ] **3.1 点偏后避免一直重复同一个位置。**

  17:12 的[QQ 音乐暂停回放](docs/live-validation.md#qq-音乐暂停与重复点击)里，歌词页暂停按钮中心约 (605, 611)，同一错点 (600, 591) 收到 6 个不同动作的派发回执。保留原历史时 6 个后续决策都重复错点，临时隐藏本轮该点的指令和派发坐标后，两轮各有 5/6 落在按钮范围内。首击偏差原因待查。实机验收需同时覆盖暂停成功后不再点击，以及用户明确要求连续操作的场景。

  [18:05 网易云音乐实测](docs/live-validation.md#网易云音乐)再次复现。暂停按钮约在 (640, 646)，模型连续 14 次点击 (637, 778)，首击激活了 Dock 上的 iTerm2。13 张后续截图都带有实际落点，模型没有纠偏。验收需覆盖点偏后前台应用已改变的情况。

- [ ] **3.2 防止已生效的点击被重复执行。**

  [17:48 实机测试](docs/live-validation.md#80-箭头与逐帧坐标实机验证)中，QQ 音乐首次点击即暂停，随后模型反复点击同一开关，共派发 15 次，最后人工停止。单独去掉位置提示仍会重复。验收要覆盖单击完成后自动结束、原本已暂停时不操作，以及用户明确要求重复点击的情况。

#### P1 · 指令正确性和语音体验

- [x] **4. 模型输出格式错误时，先本地修正，必要时重试一次。**

  `0b0eb7`「暂停」和 `8e9093`「提高音量」两次 H20 均正常完成，旧日志没有保存原指令，无法确定具体错误。[解析器](agent/src/flowdive/components/foreground/commands.py#L140)清理格式空格并区分失败原因。[前台](agent/src/flowdive/components/foreground/turn.py#L215)复用原图和对话，按需追加一次临时纠错提示。失败原文不进入日志和会话。见[格式纠错](docs/commands.md#格式纠错)和[日志定位](docs/diagnostics.md#定位指令格式错误)。

  **自动化验收** 指令、前台、诊断和推理共 161 项 Python 测试通过。[前台回归](agent/tests/test_desktop.py#L939)覆盖空格修正不增加请求、只派发纠正后的动作、二次失败停止、多行拒绝、重试中接管和日志脱敏。

  **H20 联调** 用合成播放器画面测试「暂停」和「提高音量」。4 组短历史及 2 组长历史均将首次回复替换成 `pause` 或 `key:volumeup`。6 组都在一次纠错后返回可解析的点击或拖动，额外推理 167–205 ms，均复用原图。短历史纠错时 KV 命中 0，长历史各命中 2,112 个 token。未操作真实桌面，未验证音量变化。

- [x] **5. 区分暂停助手和控制播放器。**

  原日志中第二次「暂停」和明确的「播放音乐」都返回 `hold`。第 4 项联调还有两次未操作就声称「已暂停」。这些回复格式合法，不能靠解析器纠正。

  **方案 B** [中文提示](agent/src/flowdive/builtin/prompts/zh/foreground.md)和[英文提示](agent/src/flowdive/builtin/prompts/en/foreground.md)要求根据最新请求和当前画面判断目标。前台是播放器且没有其他任务时，「暂停」默认指暂停播放。`hold` 只暂停助手。新请求的[首图](agent/src/flowdive/components/foreground/turn.py#L165)注明本轮尚未操作。继续用现有回执和后续截图核实效果，画面未更新先等，不增加独立的复核模型。详见[动作协议](docs/commands.md#暂停助手和控制应用)。

  **验收** 指令、前台和推理共 158 项 Python 测试通过。[模拟 WebSocket](agent/tests/test_desktop.py#L529)验证点击一次后收到 `sent`，180 ms 时画面未变，等待后 720 ms 看到目标状态才结束。调试中出现过把上轮 `hold` 沿用到「暂停音乐」的情况，因此保留多轮复测。最终版[播放器联调](tests/live/player.py)用 H20 和合成画面，中英文各 10 个场景，分别跑两轮，40 次均通过。另查中英文打开 Word、QQ 音乐的指令及两句问答。未向真实桌面发送动作，实际播放器效果待实机验证。

  **后续复测** 语音修改时收窄了接续提示，只有前一条是用户输入或助手提问才会触发。另测普通播放器，两批中文 20/20，英文 18/20。英文两次在暂停助手后说「Play music」仍收到 `hold`，保留为第 5 项待跟踪问题。

- [ ] **5.1 根据播放器按钮判断当前状态。**

  [17:55 QQ 音乐复测](docs/live-validation.md#qq-音乐)中，播放器正在播放，模型将可点击的「暂停」误读为已暂停，未发送操作。用播放和暂停两种初始状态分别验证，核对界面和实际播放进度。

- [ ] **5.2 区分等待界面刷新与等待后台任务。**

  [网易云音乐冷启动](docs/live-validation.md#网易云音乐)时，首图仍是旧窗口，模型输出 `wait:D7`，实际会话没有 D7。验证无后台任务时使用 `wait` 重新观察，已有委派时只等待实际登记的任务。

- [x] **6.1 百炼按 400 ms 快速断句，Mac 只在异常时收尾。**

  旧日志中 19 次开口均有定稿，4 次本机收尾，3 次的低音量统计包含开口前的时间。11:38:05 本段约 2 秒，日志却显示 `quiet_ms=37601`。[分句逻辑](macos/FlowDive/Speech/ASR.swift#L41)现按本句计时。收到本句的云端结束事件后停止本机收尾判断，最多等定稿 2500 ms。超时只保留草稿，迟到定稿不执行。

  **验收** 17 项 Swift 测试通过。两批百炼合成音频共 96 次识别，[700 ms 和 400 ms 对照](docs/live-validation.md#百炼断句对照)的短指令中位耗时为 593 和 296 ms。句中停顿 250 ms 时，后者 6 次均误拆，前者均保留原句。两组都误拆了 500 和 600 ms 停顿的样本。采用 400 ms，补充通过同一会话和实时打断处理，不额外等待。另测模拟上传变慢后的重连，以及合成语音到 H20 返回 `open:QQ音乐`，未执行桌面动作。

  **连续语音** [两批联调](docs/live-validation.md#连续语音联调)共 12 个场景，6 次补全和 6 次改口都得到最终目标。27 段定稿顺序一致，27 次图片预读完成。38 项前台 Python 测试通过。提前派发仍有风险，用户改口前有 4 次已收到旧目标动作，其中 1 次在第二段首包与开口通知之间。

- [ ] **6.2 校准播报打断和回声。**

  首次播报收到首包后 476 ms 又出现开口事件。现有记录无法判定来自人声、环境音还是播报回声。

  **方案 A** 保留 macOS 原生回声消除和百炼 VAD。已增加[播放与中断日志](docs/diagnostics.md#播报与插话)和签名应用内的隔离自测。19 项 Swift 测试通过。

  **[0.2 耳机首测](docs/live-validation.md#耳机播报与打断)** 合成插话 2/2，收到开口通知后 1–2 ms 调用停止并返回。安静播报 3 次中 2 次提前停止。真人试验中用户两次确认还没说话就停了，未验收到完整口令。有开口早于播放，也有开口出现在 ASR 重连后，无法认定都是回声。

  **[0.4 耳机复测](docs/live-validation.md#04-耳机复测)** 真人首次未验收。重试时只收到一次开口通知，同一毫秒停止播报，定稿匹配「蓝色天空」。合成插话成功。安静播报 3 轮完整播完 2 轮，另 1 轮在 ASR 续连前已被打断。8 次配置回执均匹配，相关 Swift 测试通过 21 项。

  **12 月 30 日** 已拆分开麦和播报，提示外放回声风险。两路识别共用过滤逻辑，匹配旧会话 8 条短转写中的 6 条。明确停止和不同内容继续生效。

  **待测** 继续排查安静播报中的意外开口。内置扬声器另测。实际桌面另对照再次开口、云端通知和 Mac 的 `action.start`。另有两次快速重启麦克风后收不齐音频，需独立排查。

- [x] **6.3 先测百炼开口阈值，再测本地音量过滤。**

  [实测记录](docs/live-validation.md#开口阈值与本地音量过滤)共 102 次，固定静音 400 ms。A 在 0.2、0.4、0.6 下各识别对 13/13 条合成口令。两段环境声各回放两次，0.2 触发 2/4，另两档均为 0/4。B 固定 0.4，关闭、较低、较高三档本地过滤分别识别对 13、7、3 条。已采用 0.4，不增加本地过滤。

- [x] **6.4 开口先暂停播报，过滤语气词后从原位置继续。**

  [Mac 播报控制](macos/FlowDive/Speech/SpeechController.swift)保留播放队列。新指令、停止、接管或识别未定稿时清空旧队列。追问后的有效回答仍按新输入处理。24 项针对性测试通过。[耳机合成插话实测](docs/live-validation.md#可恢复的播报暂停)验证「嗯」后同一条流播完，「蓝色天空」后原流取消。6.2 继续排查误开口的来源。

- [x] **7. 让模型解释应用简称，Mac 只打开唯一匹配的应用。**

  原来单说 Word 未命中。本次历史记录里模型给了全名，实际卡在当时的确认阶段。[方案对比](docs/live-validation.md#应用名称与-spotlight-对照)后保留一个 `open` 入口，读取应用自带名称。找不到或重名时，前台收到原因和新截图，可换全名、观察聚焦结果或追问。

  **[验证](docs/live-validation.md#应用查找重构验证)** 中英文各 18 项只读查找符合预期。Word、QQ 音乐、计算器、访达均唯一命中，QQ 不会命中 QQ 音乐。模拟桌面验证了查找失败后的逐步操作，其他未执行回执仍暂停。

- [x] **7.1 在真实 Spotlight 中验证焦点、结果选择和启动。**

  此前版本的[内屏实测](docs/live-validation.md#打开应用与内屏聚焦实测)通过。指定点击内屏菜单栏的聚焦图标后，模型观察到输入框，输入「计算器」，核对匹配结果后按回车，计算器成为前台应用。Word 和 QQ 音乐也分别通过真实语音服务加合成画面、签名浮窗加真实画面两组测试。

- [x] **7.2 聚焦只用一次快捷键，未出现在共享屏时停止。**

  此前版本沿用 `key:cmd+space`。Mac 当时会在取图时核验焦点和搜索框位置，位置未知、跨屏或在其他屏幕时终止本轮。不会改点菜单栏，也不切换共享范围。[模型回放与针对性测试](docs/live-validation.md#聚焦快捷键与共享屏检查)通过。内屏实测已通过，重新输入中文「计算器」后只按了一次回车，2.68 秒完成。双屏下聚焦出现在外屏时的停止行为仍待实机复验。

- [x] **7.3 按真实截图和采集时间判断动作效果。**

  [内屏实测与回放](docs/live-validation.md#视觉操作与截图计时实测)已完成。原生打开、聚焦中英文搜索、点击选中和回车共四轮通过。`wait` 后计时从 248 ms 继续到 1147 ms。共享屏始终没有聚焦框的 8 组 H20 回放均只请求一次快捷键并停止。两组在一秒前约 40 ms 停止。

- [ ] **7.4 双屏实测聚焦落到外屏时的停止行为。**

  仅共享内屏，核对[输入检查](docs/macos.md#执行动作前的检查)。验证未向原窗口或外屏输入、未重复按键或切换共享屏。单屏回放不能覆盖真实跨屏焦点变化。

#### P1 · 图片预读和缓存

- [ ] **8. 查明截图变化，验证图片预读的实际收益。**

  开口预读一张，定稿重新截图。首图 17 对的编码长度均不同，[逐字节比较](agent/src/flowdive/components/foreground/turn.py#L204) 全部未命中。Mac 本地增加变化区域比例、前台窗口是否变化等统计，不记录画面内容。先用静止窗口、局部动画、切窗三种场景对照开启和关闭预读，分别测量首字延迟、首动作延迟和 GPU 开销。

  **验收** 静止时应能命中相同图，变更时以新图和当前窗口为准。不要为了命中缓存跳过点击前复核。

- [ ] **9. 分开统计预读完成、图片复用和 KV 命中。**

  把预读帧、正式帧、生成请求按轮次和步骤关联。分别报告预读提前量、相同图片比例、历史图上传去重、正式请求的 token 命中。记录取消发生在截图、推理还是动作执行。

  **验收** 能用一份脱敏报告解释「预读成功但新图没复用」。已取消的请求单列，不能记为零命中或成功。

#### P2 · 连续使用

- [ ] **10. 避免无效语音占满截图历史。**

  本次 17 个正式输入、2 张动作后截图，已保存 19 张。后台授权全程关闭，未触发压缩。当时采用 32 张截图的上限。当前[后台压缩](docs/session.md#后台压缩)按 Fast 实际 token 用量触发，仍需后台授权。

  **验收** 独立语气词不写入正式历史，接近上限时说明原因和可选操作。未授权时不向后台发送材料。

### 参考实现与取舍

| 参考 | 借鉴点 | FlowDive 的验证重点 |
| --- | --- | --- |
| 本地语音与回执 | 识别独立语气词，按命令编号匹配动作回执 | 过滤要早于任务提交，同时不能忽略「停」等短指令。单靠定稿过滤无法挽回已经被开口中断的任务 |
| FlashCUA · `bba0ce4` · `live/mac/Sources/Live/Eyes.swift`、`live/session.py` | 持续取图，结合动作完成时间选择新画面，向模型说明截图时机 | 先用相同场景比较按需截图和持续取图的首动作耗时、网络流量及 GPU 消耗。两种方式都要验证目标仍然有效 |

### 复盘依据

#### QQ 音乐

| 时间 | 轮次 | 结果 |
| --- | --- | --- |
| 11:36:13.264 | `263397` 打开 QQ 音乐 | 定稿后 338 ms 开始执行，628 ms 收到激活回执。下一张图前台为 QQ 音乐，随后生成播报 |
| 11:36:16.897 | `0b0eb7` 暂停 | 解析失败，未派发 |
| 11:36:20.687 | `7bada4` 暂停 | 返回 `hold`，未操作播放器 |
| 11:36:23.916 | `558994` 播放音乐 | 返回 `hold`，未完成用户要求 |
| 11:36:26.961 | `0fc9b1` 暂停音乐 | 点击坐标 (682, 595)，74 ms 回执成功。会话第 12 和 16 条画面里，按钮由双竖线变为三角形，随后 `done` |
| 11:36:30.724 | `d4d1ba` 嗯 | 被下一段开口打断，推理取消 |
| 11:36:33.151 | `8e9093` 提高音量 | 解析失败，未派发 |
| 11:36:37.752 | `cc5d69` 嗯 | 开始处理点击，11:36:38.658 接管，缺少回执。不能认定音量改变 |

#### Word 为什么没打开

| 时间 | 证据 |
| --- | --- |
| 11:38:17.240 | `7e1154` 完成预读，早于语音提交 771 ms |
| 11:38:18.011 | 「打开 Word」提交。11:38:18.169 再次开口，原推理请求 `cfa1c0` 被取消，无输出 |
| 11:38:18.868 | 新轮 `30ea3e` 定稿为「是」。模型结合历史返回 `open:Microsoft Word` |
| 11:38:19.307 | Mac 进入 `action.review`。此前的点击没有回执，Python 要求确认。当天旧版 Mac 对普通应用启动没有单独的确认要求 |
| 11:38:23.568 | 再次开口，待确认动作被清除。随后接管，迟到定稿被丢弃。本条没有 `action.start`、`open.lookup` 或 `open.activated` |

#### 三端核对

| 检查项 | 结果 |
| --- | --- |
| 系统授权 | 11:36:00.897 辅助功能变为 `granted`。系统复查麦克风、屏幕录制和辅助功能均已授权 |
| 语音 | 19 次开口、19 次结束、19 次定稿。17 次提交，2 次在接管后被丢弃。`asr.unmatched` 的 19 条均为 `conversation.item.created`，没有证据表明丢失定稿 |
| 播报 | Python 产生 5 次 `say`，Mac 有 4 轮进入播报队列，2 轮记录了首段音频和合成完成。其余涉及新开口打断或旧轮消息丢弃。合成完成不能证明扬声器完整播放 |
| 截图 | [单帧采集](macos/FlowDive/Desktop/Screen.swift#L65)，没有持续上传视频流。38 次请求，37 张编码成功，1 次接管时取消。18 张预读图、17 张正式首图、2 张动作后图。均为 1280 × 832，截图到编码中位耗时 66 ms |
| 预读 | 19 次本机启动，18 次到 H20，17 次完成，1 次服务端取消，1 次在本机截图阶段取消。17 次正式提交中有 16 次预读已提前完成，提前量 108–1710 ms，中位约 756 ms。其余 1 次提交时预读被取消。另有 1 次预读已完成，因接管而未正式提交 |
| 图片 | 首图配对看每轮第一条 `frame.save.start.reused`，17 次均为 false。预读图只在内存中，无法事后确认具体哪块像素变化。仅凭不同帧编号不能判断变图 |
| 推理 | 本机与 H20 的 18 个预读请求和 19 个正式推理请求编号全部对应。正式推理 14 次完成、5 次取消。14 次中有 12 条合法指令、2 条解析失败。其中 12 次为已完成的首步生成，从语音提交到本机 Python 收到首字为 317–426 ms |
| KV 缓存 | 14 次完成的推理共复用 111,936 / 140,023 个输入 token，约 79.94%，含两次动作后观察。只看完成的 12 次首步为 105,600 / 128,962，约 81.88%。这些数据能证明前缀命中。图片预读具体节省了多少时间还需对照测试 |
| 具体样本 | 打开 QQ 音乐的预读前缀 1,650，正式命中 0 / 1,690。暂停音乐命中 4,224 / 7,141。产生 Word 指令的「是」命中 19,008 / 20,419。原始「打开 Word」推理中止，没有用量结果 |
| 任务结果 | 17 个正式轮次中 8 个正常结束、7 个取消、2 个解析失败。正常结束包括 `hold` 和语音回复，不能作为任务成功率。4 次桌面派发中 2 次有成功回执、1 次执行中接管、1 次停在确认页 |
| 退出 | 6 次远端取消均收到 200。11:38:41.929 Mac 正常退出，11:38:42.129 H20 释放会话返回 204，活动任务为 0 |

复查入口见[诊断说明](docs/diagnostics.md)、[动作协议](docs/commands.md)和[实机验证](docs/live-validation.md)。用 `turn` 关联 Mac 与 Python，用 `request` 关联 Python 与 H20。耗时在同一台机器内计算。文档只记录排查所需的短指令、编号片段与统计，不附原始屏幕、音频、密钥或完整日志。
