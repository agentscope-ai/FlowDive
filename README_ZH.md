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

<p align="center">
  <a href="https://agentscope-ai.github.io/FlowDive/zh/"><img alt="项目主页" height="22" src="https://img.shields.io/badge/项目主页-04796e?logo=safari&amp;logoColor=white"></a>
  <a href="docs/guide/zh/start.md"><img alt="快速开始" height="22" src="https://img.shields.io/badge/快速开始-047e9b?logo=rocket&amp;logoColor=white"></a>
  <a href="docs/guide/zh/results.md"><img alt="评测结果" height="22" src="https://img.shields.io/badge/评测结果-0969c3?logo=speedtest&amp;logoColor=white"></a>
  <a href="CONTRIBUTING_ZH.md"><img alt="参与贡献" height="22" src="https://img.shields.io/badge/参与贡献-345ac4?logo=github&amp;logoColor=white"></a>
  <a href="https://agentscope-ai.github.io/FlowDive/zh/#demo"><img alt="分章节观看" height="22" src="https://img.shields.io/badge/分章节观看-5149be?logo=airplayvideo&amp;logoColor=white"></a>
  <a href="docs/demo/recording.md"><img alt="提示词与动作记录" height="22" src="https://img.shields.io/badge/提示词与动作记录-713eb3?logo=gnubash&amp;logoColor=white"></a>
</p>

<p align="center"><strong>一台 Mac，一段对话，并行完成多项任务。</strong></p>

https://github.com/user-attachments/assets/b40ec872-a4c3-4c5b-a518-fa48d7606def

<p align="center">
  <strong>🔇 95 秒无声实录 · 青色是前台操作，紫色是后台任务。</strong>
</p>

## 💡 FlowDive 是什么？

**FlowDive 是一个开源的 macOS 桌面智能体。** 用语音或文字告诉它想做什么。它能在你选的屏幕上操作应用，把耗时的工作交给后台，并在你改口时停下来听。语音在 Mac 上识别，回复显示在浮条里。

### 一边做 PPT，一边搭网页

实录里，FlowDive 在 PowerPoint 做了一页 ReMe 介绍，后台同时制作交互网页。幻灯片保存后，前台等了 8 分 30 秒。网页交付 1.43 秒后，前台向 Chrome 发出了打开网页的指令。中间没有人再提醒它。

<!-- demo:player -->

左侧是 Mac 实录，右侧是英文指令和动作记录。底部青线代表桌面操作，紫线代表后台任务。

### 比如，请它帮你填一张采购单

> “买 12 把椅子，后台帮我比一下这三家的报价，运费也算上。先把数量填好，挑最便宜的，只存草稿。”

<img src="docs/figure/parallel.svg" width="100%" alt="前台填入 12 把椅子，同时后台比较 816、540 和 948 美元。两边汇合后，前台填入最低总价 540 美元，只保存草稿。">

在[采购表示例](docs/guide/zh/examples.md#在本地采购表里保存草稿)中，第二家每把 42 美元，整单运费 36 美元。前台填入了 **12、青竹、540 美元**，保存一次，提交零次。

## ✨ 为什么用 FlowDive？

| 你遇到的情况 | FlowDive 怎样配合 |
| --- | --- |
| 刚要填金额，想先核对运费 | 借助[人机双控](docs/guide/zh/workflow.md)，开口补一句“金额先别填”，前台会暂停待发的操作。也可以直接接手键鼠。 |
| 比价还要一会儿，数量已经确定 | 把比价[委派给后台](docs/guide/zh/tasks.md)，前台先填数量。只有需要金额时，前台才等结果。 |
| 聊了很久，最早的要求还得算数 | [上下文压缩](docs/guide/zh/context.md)把早期要求和进度整理成摘要，期间新增的更正和结果完整保留。原始记录仍在 Mac 上。 |
| 团队已有自己的后台框架 | 开发者可以通过适配器[接入其他 Background Harness](docs/guide/zh/harness.md)，复用现有桌面操作和任务卡。 |

## 🚀 快速开始

**先用文字试一次，只需一把百炼 API Key。** 准备 macOS 14+、Git、Python 3.12 和带 Swift 5.10+ 的 Xcode 命令行工具。不需要 GPU，也不用打开麦克风或后台权限。

### 1. 安装

```bash
git clone https://github.com/agentscope-ai/FlowDive.git
cd FlowDive
python3.12 -m venv .venv
make setup
```

### 2. 填写 .env

```bash
cp -n .env.example .env
open -e .env
```

在 `export FLOWDIVE_API_KEY=` 的等号后粘贴百炼密钥，保存并关闭文件。[示例](.env.example)里的 `FLOWDIVE_BASE_URL` 已指向百炼，`FLOWDIVE_MODEL` 默认为 `deepseek-v4.1-flash-1214`。已有的 `.env` 会保留。

### 3. 启动

```bash
source .env && make app
```

菜单栏出现飞鸟图标后，保持终端运行。打开「文本编辑」新建空白文稿，把私人窗口移出要共享的屏幕。点击飞鸟开始会话，选择一块屏幕，按提示授予录屏和辅助功能权限。

**试一句“指出文件菜单的位置”。** 点击浮条中间输入这句话，看看菜单旁是否出现一个短暂的圆圈。按 **Esc** 可停止前台操作，试完在显示器菜单关闭共享。

共享后，FlowDive 能自动点击和输入。截图、指令和相关历史会发给所选模型服务，调用可能收费。[查看数据与权限](docs/guide/zh/privacy.md) · [安装与排错](docs/guide/zh/start.md)

## 🔌 按需开启

| 想用什么 | 怎么开 |
| --- | --- |
| 语音输入 | 运行一次 `make models`，再[打开麦克风](docs/guide/zh/controls.md)。Silero VAD 判断何时说话，SenseVoice 在 Mac 上转写。音频留在本机。 |
| 后台委派和历史压缩 | `make setup` 已安装默认框架的依赖。在「共享与权限」中[开启后台任务](docs/guide/zh/tasks.md)。普通委派可执行命令、联网和读写本机文件，压缩任务只读。[先了解权限](docs/guide/zh/privacy.md) |
| 其他模型 | 修改 [Responses API 配置](docs/guide/zh/settings.md#模型配置) 后重新加载 `.env` 并重启。将 `FLOWDIVE_MODEL` 留空可在 Mac 面板里选模型。 |

## 🧠 FlowDive 如何工作？

Mac 上的 **Swift 应用**负责浮条、麦克风、截图和键鼠。**Python 控制器**管理会话和模型调用。两者通过本机 WebSocket 全双工通信，等待模型时仍能接收打断。

**Background Harness**（后台执行框架）负责独立任务和历史压缩。控制器通过 [`BaseBackground` 接口](agent/src/flowdive/components/background/base.py)发起、管理和取消任务。默认框架与前台 Fast 和可选复核 Slow 共用一套 **Responses API** 配置。

### 人机双控，随时可以改口

Fast 根据最新截图和本轮必要的参考画面，每次只选下一步。比如填完数量，Mac 会回报输入是否发出，下一张截图才能看出表里是不是真的写了 12。默认关闭 Slow，无需先等一轮规划。

<img src="docs/figure/desktop.svg" width="100%" alt="Fast 根据截图选动作，Mac 核对并发出输入，再取新画面。用户开口时暂停，确认改口后换用新指令，误触发则重新看屏。">

等待模型时，Mac 仍能接收语音和键鼠事件。开始说话就暂停待发动作，临时字幕只供预览。确认改口后按新要求重新看屏。若只是噪声，核对画面后可继续原任务。已经发出的输入无法靠打断撤销。

[查看打断时序和动作回执](docs/guide/zh/workflow.md) · [查看提示词与短指令](docs/guide/zh/prompts.md)

### 长会话怎样换成摘要

假设采购持续了很多轮。开启后台权限后，最近一次 Fast 请求的用量达到默认 100 万 token 窗口的 **40%** 时，后台会启动一个只读任务，整理当时可见的历史。前台仍可继续填表。

<img src="docs/figure/compaction.svg" width="100%" alt="达到 40% 时固定旧历史，后台生成摘要。切换后，新增的更正和比价结果原样接在摘要后。达到 90% 时若仍未完成则等待。">

如果这时补了一句“金额先别填”，这句话会原样接在摘要后。控制器只在步骤之间或空闲时切换，并复查授权和原记录。用量达到 **90%** 时会等待进行中的压缩，仍无法切换就暂停。短任务通常走不到这一步。

[查看用量计算、快照和失败处理](docs/guide/zh/context.md)

### 委派结果怎样回到桌面

你只管说“后台帮我比价”。下面是 FlowDive 内部的指令，用户无需记编号。

1. **前台发出委派指令** `delegate:比较含运费总价`。控制器分配编号，例如 `D1`，把简短要求和带截图的会话快照交给 Background Harness。
2. **比价和填表并行进行。** 前台先填数量。只有用到金额且结果还没回来时，才发出 `wait:D1`。最多可并行运行 10 个普通委派，历史压缩另有一个独立名额。
3. **交付时，简报写回会话。** 前台结合新截图和简报决定下一步。若前台已完成，只有仍在共享、授权有效且空闲无人接管时，才可能按原要求自动接续。

<img src="docs/figure/delegate.svg" width="100%" alt="D1 收到快照后提交简报。前台忙时下一步读取，等待 D1 时收到后继续，已完成时检查能否自动接续。">

按 **Esc** 停止前台后，迟到的结果不会自动恢复桌面操作。取消后台任务请用对应任务卡。

[查看委派文件、接续条件和取消方式](docs/guide/zh/tasks.md) · [复现实测](docs/guide/zh/examples.md)

## 📰 最新动态

- **2026 年 12 月** · 前后台统一使用 [Responses API](docs/guide/zh/settings.md#模型配置)。[语音输入](docs/guide/zh/controls.md#说话或打字)只在本机识别，无需语音服务密钥。
- **2026 年 12 月** · 查看 [ReMe 并行任务实录](docs/demo/reme-flowdive.mp4)和[动作时间表](docs/demo/recording.md)，或试试[用语音操作 QQ 音乐和 Word](docs/guide/zh/examples.md#语音指令)。
- **2026 年 12 月** · [长会话压缩](docs/guide/zh/context.md)根据前台模型返回的 token 用量触发。[查看更新记录](CHANGELOG.md)。

## 🤝 社区与贡献

欢迎用可复现的例子[报告问题](https://github.com/agentscope-ai/FlowDive/issues/new/choose)、[讨论新功能](https://github.com/agentscope-ai/FlowDive/issues)或[提交代码](CONTRIBUTING_ZH.md)。开始前可以先看[开发者指南](docs/guide/zh/develop.md)和[路线图](ROADMAP.md)。涉及安全或隐私时，请按[私密反馈说明](SECURITY.md)处理。

## 📑 研究与实验

从用户开口到执行下一步，哪些计算可以提前完成？查看 [H20 前缀复用实验](server/docs/prefix.md)、[画面准备与打断测试](docs/live-validation.md)和[研究记录](server/docs/research.md)。[评测指南](docs/guide/zh/results.md)介绍了服务端计时和桌面任务完成时间各自的测量范围。

## 📊 实测结果

| 实测任务 | 验收结果 | 指令到完成 |
| --- | --- | ---: |
| [Microsoft Word](docs/guide/zh/examples.md#在-word-中比较报价) | 写入 Birch，总价 540 美元，比第二名节省 276 美元。原表未变。 | 25.56 秒 |
| [本地采购表](docs/guide/zh/examples.md#在本地采购表里保存草稿) | 数量 12，供应商青竹，总价 540 美元。保存 1 次，提交 0 次。 | 28.47 秒 |

两行分别来自一次成功运行，使用虚构报价。录制时前台使用 DeepSeek V4.1 Flash，后台使用 Qwen3.8 Max。早期尝试也出现过指令格式错误和服务额度不足。[查看条件与局限](docs/guide/zh/results.md)。

## 📚 文档

| 栏目 | 文档 |
| --- | --- |
| 快速开始 | [运行第一个任务](docs/guide/zh/start.md) · [模型与可选功能](docs/guide/zh/settings.md) |
| 使用指南 | [项目概览](https://agentscope-ai.github.io/FlowDive/zh/overview.html) · [语音与浮条](docs/guide/zh/controls.md) · [数据与权限](docs/guide/zh/privacy.md) · [复现实测](docs/guide/zh/examples.md) |
| 工作原理 | [双控与打断](docs/guide/zh/workflow.md) · [任务委派](docs/guide/zh/tasks.md) · [上下文压缩](docs/guide/zh/context.md) |
| 开发者 | [开发与测试](docs/guide/zh/develop.md) · [接入后台框架](docs/guide/zh/harness.md) · [桌面通信协议](docs/guide/zh/protocol.md) |
| 提示词 | [模型角色](docs/guide/zh/prompts.md) · [动作速查](docs/guide/zh/actions.md) |
| 评测与研究 | [桌面端评测](docs/guide/zh/results.md) · [H20 前缀复用实验](docs/guide/zh/experiments.md) |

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
