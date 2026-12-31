# FlowDive 文档目录

[中文网站](https://agentscope-ai.github.io/FlowDive/zh/) · [English website](https://agentscope-ai.github.io/FlowDive/) · [产品路线图](../ROADMAP.md) · [参与贡献](../CONTRIBUTING_ZH.md)

[观看 ReMe 并行任务实录](demo/reme-flowdive.mp4) · [演示脚本](demo/README.md) · [逐条查看提示词、动作与回执](demo/recording.md)

默认使用百炼 DeepSeek，只填 [`FLOWDIVE_API_KEY`](guide/zh/settings.md#模型配置) 即可。前后台共用 Responses API。需要[语音输入](guide/zh/controls.md#说话或打字)时执行 `make models`。麦克风音频仅在 Mac 上识别，回复以文字显示。

## 用户指南 / Guides

| 主题 | 简体中文 | English |
| --- | --- | --- |
| 快速开始 | [运行第一个任务](guide/zh/start.md) · [模型与可选功能](guide/zh/settings.md) | [Run your first task](guide/en/start.md) · [Models and features](guide/en/settings.md) |
| 使用指南 | [项目概览](../README_ZH.md) · [语音与浮条](guide/zh/controls.md) · [数据与权限](guide/zh/privacy.md) · [复现实测](guide/zh/examples.md) | [FlowDive overview](../README.md) · [Voice and controls](guide/en/controls.md) · [Data and permissions](guide/en/privacy.md) · [Recorded examples](guide/en/examples.md) |
| 工作原理 | [双控与打断](guide/zh/workflow.md) · [任务委派](guide/zh/tasks.md) · [上下文压缩](guide/zh/context.md) | [Shared control](guide/en/workflow.md) · [Background tasks](guide/en/tasks.md) · [Context compaction](guide/en/context.md) |
| 开发者 | [开发与测试](guide/zh/develop.md) · [接入后台框架](guide/zh/harness.md) · [桌面通信协议](guide/zh/protocol.md) | [Development setup](guide/en/develop.md) · [Background Harness](guide/en/harness.md) · [Desktop protocol](guide/en/protocol.md) |
| 提示词 | [模型角色](guide/zh/prompts.md) · [动作速查](guide/zh/actions.md) | [Model roles](guide/en/prompts.md) · [Action reference](guide/en/actions.md) |
| 评测与研究 | [桌面端评测](guide/zh/results.md) · [H20 前缀复用实验](guide/zh/experiments.md) | [Desktop evaluation](guide/en/results.md) · [H20 experiments](guide/en/experiments.md) |

## 工程文档

第一次改桌面动作，先在本地跑通一轮测试，再沿着一条指令找到解析、执行和回执的位置。排查线上现象时，从日志里的同一个请求编号往回找。

[使用与开发](#使用与开发) · [控制与会话](#控制与会话) · [推理服务](#推理服务) · [研究设计](#研究设计) · [延迟与预读](#延迟与预读) · [委派实验](#委派实验)

## 使用与开发

| 想做什么 | 先看哪里 | 读完后可以核对 |
| --- | --- | --- |
| 启动开发环境 | [快速开始](../README_ZH.md) · [English](../README.md) | 本地自测、远端依赖和启动顺序 |
| 连接 Mac | [权限与选屏](macos.md) | 哪块屏幕可用，怎样暂停、接管和结束共享 |
| 找到负责的代码 | [跟踪一次输入](layout.md) | 从 Swift 到 Python、推理服务，再回到屏幕 |
| 定位故障 | [诊断日志](diagnostics.md) | 一轮语音、动作或取消在哪一步停下 |
| 重做设备测试 | [实机联调记录](live-validation.md) | 哪些数据来自设备，哪些条件需要重新测 |
| 试跑 ReMe 演示 | [英文演示脚本](demo/README.md) | 逐句制作双栏 PPT，等待并展示后台网页 |

## 控制与会话

- [本机协议](protocol.md)列出连接消息、动作编号和回执。开始改协议时先对照[共享样例](../tests/fixtures/desktop.jsonl)。
- [前台动作](commands.md)说明模型输出怎样解析、怎样纠错。可以在本机单独试一条指令。
- [后台委派](delegate.md)说明交接文件、任务版本和 `manage` 的权限。涉及修改或取消时先查这里。
- [会话与压缩](session.md)说明恢复所需的本地记录、预读时机和摘要何时生效。

## 推理服务

| 工作 | 入口 |
| --- | --- |
| Mac 使用 Responses API | [推理客户端](../agent/src/flowdive/components/inference/responses.py) · [真实服务测试](live-validation.md#百炼前台与本地语音) |
| 可选实验，在 Mac 验证插件或在 Linux 配一张卡 | [构建、安装与启动](../server/README.md) |
| H20 实验的图片、流式回复和取消 | [HTTP 与 SSE 协议](../server/docs/api.md) |
| 更换 vLLM 或恢复上一个版本 | [更新与回退](../server/docs/upgrade.md) |
| 重算已有结果或采集新样本 | [离线检查和在线实验命令](../server/bench/README.md) |

## 研究设计

从这里开始是实验和设计材料。判断当前行为时，以前面三栏的接口、配置和测试为准。离屏按钮、合成任务和真实桌面有不同的验证范围。

- [首版开发计划](development-plan.md)按六个阶段列出交付内容、测试条件和待实测的默认值。
- [前台 Agent 设计](foreground-design.md)从 QQ 音乐重复点击出发，说明 Fast 何时执行、Slow 如何复核，以及 Background Harness 如何交付结果并接回同一轮任务。
- [交互与推理设计](interaction-design.md)梳理语音、Mac 本地备图、Responses API 调用和实施顺序。[关键设计与验收](interaction-design.md#关键设计与验收)列出每项取舍和实测进度。
- [研究路线图](../server/docs/research.md)按问题组织 14 个课题。[评测设计](../server/docs/evaluation.md)按场景说明如何测、还缺什么证据。
- [H20 基线](../server/docs/h20.md)记录测试环境和默认配置。[调度实验](../server/docs/research.md#待验证的调度策略)列出下一步要检验的假设。
- [技术博客提纲](../server/docs/blog-plan.md)整理可引用的结果和限制。

## 延迟与预读

| 问题 | 建议阅读顺序 |
| --- | --- |
| 有缓存为什么还慢 | [前缀粒度](../server/docs/prefix.md) → [百万上下文分段计时](../server/docs/latency.md) → [多答与短轮次](../server/docs/controls.md) |
| 画面变化时是否值得预读 | [预读与打断](../server/docs/overlap.md) → [稳定性与整卡电耗](../server/docs/adaptive.md) → [停说后补读](../server/docs/last-frame.md) |
| 连续点击怎样防止点错 | [动作格式](../server/docs/action-format.md) → [跨机传图与取消](../server/docs/mac-wire.md) → [四步流水线](../server/docs/pipeline.md) |
| 用户改口时旧动作和声音怎么办 | [单句和焦点回执](../server/docs/voice-actions.md) → [双轮插话](../server/docs/voice-loop.md) → [中间稿候选](../server/docs/voice-draft.md) |
| 长历史怎样切换 | [摘要与原始回执](../server/docs/context-switch.md) → [预读让出前台](../server/docs/prefill-yield.md) → [连续打断与恢复](../server/docs/resume-prefill.md) |

## 委派实验

| 问题 | 建议阅读顺序 |
| --- | --- |
| 前台与后台能否同时工作 | [本机串并行](../server/docs/delegation.md) → [真实写作](../server/docs/qwen-writing.md) → [压缩期间收到结果](../server/docs/handoff.md) |
| 改口后怎样避免重复填写 | [选择委派和回填](../server/docs/delegate-loop.md) → [版本与旧动作](../server/docs/delegate-revision.md) |
| 同名任务如何选择 | [任务卡信息](../server/docs/delegate-targets.md) → [选卡速度和误取消](../server/docs/target-latency.md) → [回退与复核](../server/docs/hybrid.md) |
| 模型能否正确调用工具 | [取消与撤回](../server/docs/manage-calls.md) → [短提示与用户原话](../server/docs/manage-hints.md) |
