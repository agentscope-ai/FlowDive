<h1 align="center">
  <img src="docs/figure/flowdive.svg" width="42%" alt="FlowDive">
</h1>

<p align="center">
  <a href="macos/Package.swift"><img alt="macOS 14+" src="https://img.shields.io/badge/macOS-14%2B-1f334c?logo=apple&amp;logoColor=white"></a>
  <a href="macos/Package.swift"><img alt="Swift 5.10+" src="https://img.shields.io/badge/Swift-5.10%2B-d64b2a?logo=swift&amp;logoColor=white"></a>
  <a href="agent/pyproject.toml"><img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-2675b9?logo=python&amp;logoColor=white"></a>
  <a href="https://github.com/agentscope-ai/FlowDive/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/agentscope-ai/FlowDive/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="LICENSE"><img alt="License Apache-2.0" src="https://img.shields.io/badge/Apache_2.0-047f72?logo=opensourceinitiative&amp;logoColor=white"></a>
  <a href="README.md"><img alt="English" src="https://img.shields.io/badge/English-475569?logo=googletranslate&amp;logoColor=white"></a>
  <a href="README_ZH.md"><img alt="简体中文" src="https://img.shields.io/badge/简体中文-0969da?logo=googletranslate&amp;logoColor=white"></a>
</p>

<p align="center"><strong>一台 Mac，一段对话，并行完成多项任务。</strong></p>

<p align="center">
  <a href="https://agentscope-ai.github.io/FlowDive/zh/"><img alt="项目主页" height="22" src="https://img.shields.io/badge/项目主页-04796e?logo=safari&amp;logoColor=white"></a>
  <a href="docs/guide/zh/start.md"><img alt="快速开始" height="22" src="https://img.shields.io/badge/快速开始-047e9b?logo=rocket&amp;logoColor=white"></a>
  <a href="docs/guide/zh/results.md"><img alt="评测结果" height="22" src="https://img.shields.io/badge/评测结果-0969c3?logo=speedtest&amp;logoColor=white"></a>
  <a href="CONTRIBUTING_ZH.md"><img alt="参与贡献" height="22" src="https://img.shields.io/badge/参与贡献-345ac4?logo=github&amp;logoColor=white"></a>
  <a href="https://agentscope-ai.github.io/FlowDive/zh/#demo"><img alt="分章节观看" height="22" src="https://img.shields.io/badge/分章节观看-5149be?logo=airplayvideo&amp;logoColor=white"></a>
  <a href="docs/demo/recording.md"><img alt="提示词与动作记录" height="22" src="https://img.shields.io/badge/提示词与动作记录-713eb3?logo=gnubash&amp;logoColor=white"></a>
</p>

https://github.com/user-attachments/assets/b40ec872-a4c3-4c5b-a518-fa48d7606def

<p align="center">
  <strong>🔇 95 秒无声实录 · 青色是前台操作，紫色是后台任务。</strong>
</p>

## 💡 FlowDive 是什么？

**FlowDive 是一个开源的 macOS 桌面智能体。** 你用语音或文字说出目标，它就能在你选中的屏幕上操作。

### 一边做 PPT，一边搭网页

FlowDive 在 PowerPoint 里做了一页 ReMe 介绍，后台的 Codex CLI 同时制作交互网页。幻灯片保存后，前台等了 8 分 30 秒。网页交付后仅 1.43 秒，FlowDive 就向 Chrome 发出了打开网页的指令，无需再次提醒。

<!-- demo:player -->

左侧是 Mac 实录，右侧是英文指令和动作记录。底部的青色线跟踪前台，紫色线跟踪后台。

### 前台操作，后台比价

> “买 12 把椅子，比较三家的含运费总价。把最低价填进采购表，只保存草稿，先别提交。”

- **[异步任务委派](docs/guide/zh/tasks.md)**。后台 Codex 读报价时，前台就能打开采购表、填好数量。需要金额时，前台只等这次比价的结果。
- **[异步上下文压缩](docs/guide/zh/context.md)**。对话变长后，独立的后台任务读取早期对话和截图，整理成摘要。前台可以继续操作，切换摘要时保留期间新增的记录。

<img src="docs/figure/parallel.svg" width="100%" alt="前台填写数量 12，后台比较三家含运费总价 816、540、948 美元。长会话可同时整理旧记录，采购表最终保留为草稿。">

## ✨ 为什么用 FlowDive？

| 你想做什么 | FlowDive 怎样处理 | 你能核对什么 |
| --- | --- | --- |
| 跨应用操作 | 根据最新截图决定一个动作，执行后再观察 | 点击或输入后，屏幕上实际发生的变化 |
| 中途改主意 | 检测到说话时先暂停前台，听完再处理新要求 | 更正后的指令和当前画面 |
| 同时处理多件事 | 给每个 Codex 任务分配独立编号和文件目录 | 任务卡、简报和长文交付物 |
| 长时间连续工作 | 后台把较早的对话和截图整理成摘要 | 原始记录、摘要和后续对话 |
| 明天接着做 | 从菜单栏重新打开历史会话 | 先看上次进度，再选屏并继续 |

**共享范围由你决定。** 后台访问、麦克风、语音播报可以单独开启。按 **Esc** 停止前台操作，后台任务可在任务卡中单独取消。[了解哪些数据会发到云端](docs/guide/zh/privacy.md)。

## 📰 最新动态

- **2026 年 12 月** · 查看 [ReMe 并行任务实录](docs/demo/reme-flowdive.mp4)和[动作时间表](docs/demo/recording.md)，或试试[用语音操作 QQ 音乐和 Word](docs/guide/zh/examples.md#语音指令)。
- **2026 年 12 月** · [长会话压缩](docs/guide/zh/context.md)根据前台模型返回的 token 用量触发。[查看更新记录](CHANGELOG.md)。

## 🚀 快速开始

准备一台运行 macOS 14 或更高版本的 Mac，安装 Git、Python 3.12 和带 Swift 5.10 或更高版本的 Xcode 命令行工具。控制器运行在本机，推理默认直连百炼。初次体验无需 GPU、麦克风或 Codex CLI。

### 1. 安装 FlowDive

```bash
git clone https://github.com/agentscope-ai/FlowDive.git
cd FlowDive
python3.12 -m venv .venv
make setup
```

可以先执行 `make check` 和 `make test` 验证安装。这两项检查无需调用付费模型。

### 2. 启动 Mac 应用

参照 [.env.example](.env.example) 在本机创建私有的 `.env`，填写 `DASHSCOPE_API_KEY`。默认使用中文，设置 `FLOWDIVE_LANGUAGE=en` 可切换到英文。真实调用可能产生费用。

```bash
source .env
make app
```

菜单栏出现飞鸟图标后，保持终端运行。

### 3. 验证第一个动作

1. 打开「文本编辑」，新建一份空白文稿，把私人窗口移出准备共享的屏幕。
2. 点击菜单栏飞鸟，开始会话，选择要共享的屏幕，按提示授予 [Mac 权限](docs/guide/zh/privacy.md)。**共享后，FlowDive 可以自动点击和输入，截图与相关历史会发送给百炼。**
3. 点击浮条中间，输入 **“指出文件菜单的位置”**。观察菜单附近是否短暂出现圆圈。完成后关闭共享。

[安装与排错](docs/guide/zh/start.md) · [试用语音](docs/guide/zh/controls.md) · [复现实测](docs/guide/zh/examples.md)

## 🔌 在 Mac 上接入 FlowDive

| 能力 | 开启方式 |
| --- | --- |
| 桌面操作 | 在「共享与权限」中选择一块屏幕。[查看浮条操作](docs/guide/zh/controls.md)。 |
| 语音输入 | 运行 `make models` 安装本地 Silero VAD 和 SenseVoice，或选择百炼流式识别。 |
| 语音播报 | 单独开启播报。百炼会收到用于合成语音的回复文字。 |
| 后台任务与压缩 | 安装 Codex CLI，用 `codex --version` 检查安装，开启后普通委派可运行命令、联网和读写本地文件，历史压缩只读。[试一次委派](docs/guide/zh/tasks.md)。 |
| 推理实验 | [Linux vLLM 插件](server/README.md)有独立的部署和测试流程。常规 Mac 应用直接使用百炼。 |

## 🧠 FlowDive 如何工作？

在 Mac 上选择「助手模型」，桌面操作、复核、Codex 委派和历史压缩共用这个百炼模型。默认使用 DeepSeek（`deepseek-v4.1-flash-1214`）。切换后，下一条指令及其发起的任务使用新模型，进行中的任务沿用原模型。

### 每次执行一个动作

Swift 截取选定屏幕，Mac 上的 Python 控制器把当前画面和上下文交给前台模型。点击或输入前，Swift 核对目标。执行后，下一张截图显示实际变化。前台默认只用 Fast。需要再次检查结果时，在「共享与权限」中开启「额外复核（Slow）」。设置从下一条指令生效，不影响后台委派。

[跟踪一轮操作](docs/guide/zh/workflow.md) · [查看提示词](docs/guide/zh/prompts.md)

### 后台任务和会话记忆

每次委派都生成一份文件快照。`history.md` 记录对话与操作，`materials/` 保存相关截图。最多可同时运行 10 个普通任务。前台需要某个结果时按编号等待，桌面输入始终由 Mac 执行。

默认上下文窗口为 100 万 token。用量达到 **40%** 时，后台可以开始整理早期记录。前台在动作之间核对原记录是否仍然匹配，再决定是否采用摘要。用量达到 **90%** 时，前台可以暂停等待。[了解计算方式和失败处理](docs/guide/zh/context.md)。

## 🤝 社区与贡献

欢迎用可复现的例子[报告问题](https://github.com/agentscope-ai/FlowDive/issues/new/choose)、[讨论新功能](https://github.com/agentscope-ai/FlowDive/issues)或[提交代码](CONTRIBUTING_ZH.md)。开始前可以先看[开发者指南](docs/guide/zh/develop.md)和[路线图](ROADMAP.md)。涉及安全或隐私时，请按[私密反馈说明](SECURITY.md)处理。

## 📑 研究与实验

从用户开口到执行下一步，哪些计算可以提前完成？查看 [H20 前缀复用实验](server/docs/prefix.md)、[画面准备与打断测试](docs/live-validation.md)和[研究记录](server/docs/research.md)。[评测指南](docs/guide/zh/results.md)介绍了服务端计时和桌面任务完成时间各自的测量范围。

## 📊 实测结果

| 实测任务 | 验收结果 | 指令到完成 |
| --- | --- | ---: |
| [Microsoft Word](docs/guide/zh/examples.md#在-word-中比较报价) | 写入 Birch，总价 540 美元，比第二名节省 276 美元。原表未变。 | 25.56 秒 |
| [本地采购表](docs/guide/zh/examples.md#在本地采购表里保存草稿) | 数量 12，供应商青竹，总价 540 美元。保存 1 次，提交 0 次。 | 28.47 秒 |

两行分别来自一次成功运行，使用虚构报价。录制时前台使用 DeepSeek V4.1 Flash，后台由 Codex 调用 Qwen3.8 Max。早期尝试也出现过指令格式错误和服务额度不足。[查看条件与局限](docs/guide/zh/results.md)。

## 📚 文档

| 我想了解 | 推荐阅读 |
| --- | --- |
| 快速上手 | [安装与排错](docs/guide/zh/start.md) · [实测案例](docs/guide/zh/examples.md) |
| 操作 Mac | [语音与浮条](docs/guide/zh/controls.md) · [数据与权限](docs/guide/zh/privacy.md) |
| 理解智能体 | [动作循环](docs/guide/zh/workflow.md) · [任务委派](docs/guide/zh/tasks.md) · [上下文压缩](docs/guide/zh/context.md) |
| 开发与评测 | [开发指南](docs/guide/zh/develop.md) · [提示词](docs/guide/zh/prompts.md) · [实测结果](docs/guide/zh/results.md) |

## 👥 贡献者

感谢[每一位 FlowDive 贡献者](https://github.com/agentscope-ai/FlowDive/graphs/contributors)。欢迎改进翻译、补充可复现的案例，或帮助我们改善无障碍体验。

## 📄 引用

如果在研究中使用 FlowDive，欢迎引用本项目，并注明你实际评测的提交版本。

```bibtex
@software{flowdive2026,
  author = {{FlowDive contributors}},
  title = {{FlowDive}: An Open-Source Computer Use Agent for macOS},
  year = {2026},
  url = {https://github.com/agentscope-ai/FlowDive}
}
```

## ⚖️ 许可证

FlowDive 采用 [Apache License 2.0](LICENSE)。
