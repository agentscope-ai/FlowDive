<h1 align="center">
  <img src="docs/figure/flowdive.svg" width="42%" alt="FlowDive">
</h1>

<p align="center">
  <a href="macos/Package.swift"><img alt="macOS 14+" src="https://img.shields.io/badge/macOS-14%2B-1f334c?logo=apple&amp;logoColor=white"></a>
  <a href="macos/Package.swift"><img alt="Swift 5.10+" src="https://img.shields.io/badge/Swift-5.10%2B-d64b2a?logo=swift&amp;logoColor=white"></a>
  <a href="agent/pyproject.toml"><img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-2675b9?logo=python&amp;logoColor=white"></a>
  <a href="https://github.com/agentscope-ai/FlowDive/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/agentscope-ai/FlowDive/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="LICENSE"><img alt="License Apache-2.0" src="https://img.shields.io/badge/Apache_2.0-047f72?logo=opensourceinitiative&amp;logoColor=white"></a>
  <a href="README.md"><img alt="English" src="https://img.shields.io/badge/English-0969da?logo=googletranslate&amp;logoColor=white"></a>
  <a href="README_ZH.md"><img alt="简体中文" src="https://img.shields.io/badge/简体中文-475569?logo=googletranslate&amp;logoColor=white"></a>
</p>

<p align="center">
  <a href="https://agentscope-ai.github.io/FlowDive/"><img alt="Homepage" height="22" src="https://img.shields.io/badge/Homepage-04796e?logo=safari&amp;logoColor=white"></a>
  <a href="docs/guide/en/start.md"><img alt="Quick Start" height="22" src="https://img.shields.io/badge/Quick_Start-047e9b?logo=rocket&amp;logoColor=white"></a>
  <a href="docs/guide/en/results.md"><img alt="Evaluation" height="22" src="https://img.shields.io/badge/Evaluation-0969c3?logo=speedtest&amp;logoColor=white"></a>
  <a href="CONTRIBUTING.md"><img alt="Contribute" height="22" src="https://img.shields.io/badge/Contribute-345ac4?logo=github&amp;logoColor=white"></a>
  <a href="https://agentscope-ai.github.io/FlowDive/#demo"><img alt="Demo Chapters" height="22" src="https://img.shields.io/badge/Chapters-5149be?logo=airplayvideo&amp;logoColor=white"></a>
  <a href="docs/demo/recording.md"><img alt="Prompts &amp; Actions" height="22" src="https://img.shields.io/badge/Prompts_%26_Actions-713eb3?logo=gnubash&amp;logoColor=white"></a>
</p>

<p align="center"><strong>One Mac, one conversation, many tasks in parallel.</strong></p>

https://github.com/user-attachments/assets/b40ec872-a4c3-4c5b-a518-fa48d7606def

<p align="center">
  <strong>🔇 95-second silent demo · Cyan tracks the desktop. Purple tracks the background task.</strong>
</p>

## 💡 What is FlowDive?

**FlowDive is an open-source computer use agent for macOS.** Tell it what you want by voice or text, and it acts on the display you choose.

### One slide and a website, in parallel

FlowDive made a PowerPoint slide about ReMe while Codex CLI built an interactive guide. After saving the slide, FlowDive waited 8 minutes 30 seconds. When the guide arrived, it sent Chrome the open command 1.43 seconds later, without another prompt.

<!-- demo:player -->

The left side shows the Mac. The right side pairs each English prompt with the recorded commands. Follow the cyan line for desktop actions and the purple line for background work.

### Compare quotes in the background

> “Compare the delivered cost of 12 chairs. Fill in the winning quote and save a draft. Don’t submit it.”

- **[Delegate work in parallel](docs/guide/en/tasks.md).** Codex reads the quotes while the Mac opens the form and enters the quantity. The foreground waits for the price only when it needs it.
- **[Keep long conversations usable](docs/guide/en/context.md).** FlowDive gives a separate worker a snapshot of earlier turns and images. The foreground can keep working while the worker prepares a summary. Newer turns stay in order when the summary takes effect.

<img src="docs/figure/parallel.svg" width="100%" alt="The Mac enters a quantity of 12 while Codex compares totals of $816, $540 and $948. A separate worker can summarize older turns in long sessions. The draft stays unsubmitted.">

## ✨ Why FlowDive?

| When you need to… | What FlowDive does | What you can check |
| --- | --- | --- |
| Work across Mac apps | Chooses one action from the latest screenshot, then looks again | The visible change after each action |
| Change your mind | Pauses foreground work when speech begins and accepts a correction | The new instruction and the current screen |
| Run independent tasks | Gives each Codex job a task ID and its own files | A task card, a short result and any longer deliverable |
| Work through a long session | Summarizes an earlier snapshot in the background | The original journal, the summary and the newer turns |
| Return tomorrow | Reopens a saved session from the menu bar | Previous work before you choose a display and continue |

**You control sharing.** Background access, the microphone and spoken replies are separate choices. Press **Esc** to stop foreground input. Cancel a background task from its card. [See what leaves your Mac](docs/guide/en/privacy.md).

## 📰 Latest updates

- **December 2026** · Watch the [parallel ReMe session](docs/demo/reme-flowdive.mp4), inspect the [command timeline](docs/demo/recording.md), or try [voice control in QQ Music and Word](docs/guide/en/examples.md#voice-commands).
- **December 2026** · [Long sessions](docs/guide/en/context.md) now use the token count reported by the foreground model to schedule compaction. [View the changelog](CHANGELOG.md).

## 🚀 Quick start

Use macOS 14 or later, Git, Python 3.12 and the Xcode command line tools with Swift 5.10 or newer. The Mac runs the controller locally and calls DashScope for inference. You can start without a GPU, microphone or Codex CLI.

### 1. Install FlowDive

```bash
git clone https://github.com/agentscope-ai/FlowDive.git
cd FlowDive
python3.12 -m venv .venv
make setup
```

Run `make check` and `make test` to verify the installation without paid model calls.

### 2. Start the Mac app

Create a private `.env` from [.env.example](.env.example). Set `DASHSCOPE_API_KEY` and choose `FLOWDIVE_LANGUAGE=en` for English. Chinese is the default. Live model calls may incur charges.

```bash
source .env
make app
```

Look for the bird in the menu bar. Leave the terminal running.

### 3. Verify one action

1. Open a blank TextEdit document. Move private windows off the display you plan to share.
2. Start a session from the bird menu and select the display. Grant the required [Mac permissions](docs/guide/en/privacy.md). **Sharing allows automatic input and sends screenshots and relevant history to DashScope.**
3. Click the center of the floating bar and type **“Point to the File menu.”** Look for a ring around the menu. End sharing when you finish.

[Installation and troubleshooting](docs/guide/en/start.md) · [Try voice input](docs/guide/en/controls.md) · [Run the demos](docs/guide/en/examples.md)

## 🔌 Connect FlowDive to your Mac

| Capability | How to enable it |
| --- | --- |
| Desktop actions | Choose one display in **Sharing & permissions**. [Learn the controls](docs/guide/en/controls.md). |
| Voice input | Run `make models` for local recognition with Silero VAD and SenseVoice, or choose streaming recognition on DashScope. |
| Spoken replies | Enable read-aloud separately. DashScope receives the reply text for speech synthesis. |
| Background jobs and compaction | Install Codex CLI, check `codex --version` and review [permissions](docs/guide/en/privacy.md). Delegates can run commands, use the network and read or write local files. Compaction stays read-only. [Run a delegated task](docs/guide/en/tasks.md). |
| Inference experiments | The [Linux vLLM plugin](server/README.md) has its own setup and measurements. The standard Mac app uses DashScope. |

## 🧠 How FlowDive works

Choose one **Assistant model** on the Mac for desktop actions, review, Codex delegation and history compaction. The default is DeepSeek (`deepseek-v4.1-flash-1214`) on DashScope. A change applies to your next instruction and the jobs it starts. Running tasks keep their original model.

### One action at a time

Swift captures the chosen display. A Python controller on the Mac sends the current view and context to the selected model. Before a click or keystroke, Swift checks the target. The next screenshot shows what changed. The foreground uses Fast alone by default. Turn on **Extra review (Slow)** in Sharing & Permissions for an additional check starting with the next instruction. Background jobs run independently.

[Follow a turn](docs/guide/en/workflow.md) · [Inspect the prompts](docs/guide/en/prompts.md)

### Background tasks and memory

A delegated task gets a snapshot with `history.md` and image files under `materials/`. Up to ten ordinary tasks can run concurrently. If the foreground needs one result, it waits for that task ID. The Mac remains responsible for desktop input.

A separate worker can start at **40%** of the configured one-million-token window. At a step boundary, the controller checks that the earlier history still matches before adopting the summary. At **90%** it can pause to avoid overrunning the window. [See the calculation and failure cases](docs/guide/en/context.md).

## 🤝 Community and contributing

[Report a bug](https://github.com/agentscope-ai/FlowDive/issues/new/choose) with a reproducible example, [discuss a feature](https://github.com/agentscope-ai/FlowDive/issues) or [send a pull request](CONTRIBUTING.md). Start with [the developer guide](docs/guide/en/develop.md) and [roadmap](ROADMAP.md). Use [private reporting](SECURITY.md) for security or privacy issues.

## 📑 Research and experiments

How much work can move off the path to the next action? Explore the [H20 prefix reuse experiments](server/docs/prefix.md), [screen preparation and interruption tests](docs/live-validation.md) and [research notes](server/docs/research.md). The [evaluation guide](docs/guide/en/results.md) separates server timings from desktop task completion.

## 📊 Evaluation results

| Recorded run | What the test verified | Time to completion |
| --- | --- | ---: |
| [Microsoft Word](docs/guide/en/examples.md#compare-bids-in-word) | Saved Birch at $540, $276 below the next bid. The original table stayed intact. | 25.56 s |
| [Local purchase form](docs/guide/en/examples.md#save-a-draft-in-the-local-form) | Saved 12 chairs from 青竹 at $540. One save and zero submissions. | 28.47 s |

These are individual successful runs on synthetic data, measured from the instruction to completion. They used DeepSeek V4.1 Flash and Codex with Qwen3.8 Max. Earlier attempts also encountered invalid instructions and provider errors. [Read the conditions and limitations](docs/guide/en/results.md).

## 📚 Documentation

| I want to… | Read |
| --- | --- |
| Get started | [Installation](docs/guide/en/start.md) · [Demos](docs/guide/en/examples.md) |
| Use the Mac app | [Voice and controls](docs/guide/en/controls.md) · [Data and permissions](docs/guide/en/privacy.md) |
| Understand the agent | [Action loop](docs/guide/en/workflow.md) · [Delegation](docs/guide/en/tasks.md) · [Context compaction](docs/guide/en/context.md) |
| Extend or evaluate FlowDive | [Development](docs/guide/en/develop.md) · [Prompts](docs/guide/en/prompts.md) · [Results](docs/guide/en/results.md) |

## 👥 Contributors

Thanks to [everyone who has contributed to FlowDive](https://github.com/agentscope-ai/FlowDive/graphs/contributors). Improvements to translations, reproducible examples and accessibility are welcome.

## 📄 Citation

If you use FlowDive in research, cite the project and include the commit you evaluated.

```bibtex
@software{flowdive2026,
  author = {{FlowDive contributors}},
  title = {{FlowDive}: An Open-Source Computer Use Agent for macOS},
  year = {2026},
  url = {https://github.com/agentscope-ai/FlowDive}
}
```

## ⚖️ License

FlowDive is available under the [Apache License 2.0](LICENSE).
