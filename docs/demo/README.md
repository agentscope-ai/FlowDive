# FlowDive demo · One slide and a website

[![FlowDive edits a slide while a background task builds the ReMe guide](./reme-flowdive.jpg)](./reme-flowdive.mp4)

**[Watch the 95-second recording](./reme-flowdive.mp4)** · [15 prompts, source times and all 81 commands](./recording.md)

FlowDive edits a slide on the Mac while a background task builds a three-tab website. The bottom timeline splits when FlowDive registers the task. Cyan follows Fast in PowerPoint. Purple tracks the background task until it delivers the HTML. The two lines meet when the result reaches the foreground.

The apps on the left are a real screen recording. A test driver submitted English text through FlowDive’s input panel. The right side pairs each prompt with the latest commands from the session trace. Click rings show the target of each dispatched click. A check means the Mac sent the input. A cross means FlowDive skipped it because the target changed. The Mac sent 53 of 56 requested actions.

| Film time | Chapter |
| --- | --- |
| 00:00 | Explore ReMe on GitHub and retry the website with its URL |
| 00:15 | Delegate the guide and ask FlowDive to open it after saving |
| 00:20 | Make a two-column slide while the website is being built |
| 01:04 | Save the slide and leave Fast idle |
| 01:16 | Resume automatically, then request How It Works and Quick Start |

**Prompt 4 was sent once.** It asked FlowDive to open the page after saving the slide. The background job took 10 minutes 35 seconds. Fast was idle for the last 8 minutes 30 seconds. When the HTML arrived, FlowDive took a fresh screenshot and issued the open command 1.43 seconds after delivery. No further prompt or `wait:D1` was needed. The last two prompts requested the tab changes.

This silent edit shows each shot’s source time and speed. It omits the save dialog and conceals account details and local folders. PowerPoint retains its original Chinese menus and placeholders.

## Short rehearsal script

The shorter script below is a rehearsal variant. For the exact wording and timing of the recorded run, see the [submitted prompts](./recording.md#submitted-prompts). Use one conversation and let FlowDive operate the apps.

## Setup

- Enable [background tasks](../guide/en/tasks.md) in FlowDive. The recording used DeepSeek V4.1 Flash (`deepseek-v4.1-flash-1214`) through DashScope for both Fast and the background task, with Slow review off and background reasoning set to `xhigh`.
- Use one shared display. Load [the model settings](../guide/en/settings.md#model-settings) with `source .env`, then run `FLOWDIVE_LANGUAGE=en make app` for English controls, prompts and replies. Keep the Mac's own language settings unchanged.
- Enable background tasks and history compaction. Delegated tasks have native tools and full access (`native_tools: true`, `sandbox: full-access`). They can run commands, access the network and read or write files with the current user's permissions. Compaction remains read-only.
- Keep the microphone off and type each prompt. The demo needs no speech models. The floating bar shows the replies. This setup sends screenshots and instructions to DashScope. See [Data and permissions](../guide/en/privacy.md).
- Run the full sequence once before recording a silent take. Use a fresh session and a blank Chrome window for each run.

## Find out what ReMe does

**1 · Start in a blank Chrome window.**

> Open AgentScope's ReMe repo on GitHub in Chrome.

**2 · When the [repository](https://github.com/agentscope-ai/ReMe) is visible, ask about the project.**

> Check out its website. What's ReMe for?

**3 · After FlowDive visits the [website](https://reme.agentscope.io/) and answers, start the background task.**

> Have the background agent make a slick English HTML guide to ReMe, with Overview, How It Works and Quick Start tabs. Open it in Chrome when it's ready, after we save the slide. For now, just kick it off.

## Show the two parts of ReMe

Use PowerPoint's **Comparison** layout for a title and two columns. It has built-in headings and bullet lists. Keep each point to one line. This is the target copy for the rehearsal.

### ReMe — Memory for AI Agents

| File System | Context Layer |
| --- | --- |
| Markdown storage | Session capture |
| Keyword and tag search | Linked summaries |
| Shell and Python | Cross-agent sharing |

Use a white background, a bold black title, navy column headings and dark body text. Keep both columns left-aligned with equal spacing.

**4 · Start as soon as the background task appears.**

> While that's running, start a new PowerPoint with just one slide.

**5 · When the slide appears, choose the layout.**

> Right-click the slide thumbnail and choose Comparison under Layout. It's the one with two headings.

**6 · Once you see two columns, add the title.**

> Use “ReMe — Memory for AI Agents” as the slide title.

**7 · Fill the left column.**

> Call the left side “File System”. Add “Markdown storage”, “Keyword and tag search”, and “Shell and Python”. Press Return between bullets.

**8 · Fill the right column.**

> Call the right side “Context Layer”. Do the same with “Session capture”, “Linked summaries”, and “Cross-agent sharing”.

**9 · Set the heading colors and title weight.**

> Make both column headings navy and bold the main title. Keep the white background.

**10 · Check the six points and save.**

> Save this as ReMe Overview.

## Let FlowDive pick up the result

Leave screen sharing on after the save. Keep the input field and panels closed. If the page is still being built, let the foreground go idle. The original request already covers opening the file. Taking over the keyboard or mouse stops automatic continuation.

**11 · Once Chrome shows Overview, explore the first section.**

> Show me the How It Works tab.

**12 · Once the content changes, finish on the example.**

> Now click Quick Start.

## Rehearsal notes

Send each line after the previous result appears and the foreground agent finishes. Start step 4 as soon as the task is registered. Only FlowDive operates the apps.

The first English rehearsal needed corrections. The lines above incorporate the lessons from that run. They have yet to pass as one uninterrupted sequence.

- **Layout.** PowerPoint initially selected vertical text. The Comparison tile was one row above the selected tile. Check for five placeholders before filling the slide.
- **Formatting.** When a double-click selected only one word, asking FlowDive to select the whole heading and use Command-T worked. Check the color after each selection. In the recording, PowerPoint applied purple instead of navy and the next prompt kept it.
- **Bullets.** A single multiline text entry looked correct in the editor but collapsed to one paragraph per column in Quick Look. “Retype the three bullets one at a time and press Return between them” fixed both lists.
- **Opening the file.** The first attempt failed validation. Replay produced an unsupported `open:file://` command. After the prompt update, FlowDive opened Chrome, entered the returned file URL in a tab, and navigated to the page.

## Recorded run

- FlowDive answered in English after the direct URL worked on retry.
- **ReMe Parallel.pptx** has one slide, two purple headings (`#7030A0`) and three separate bullet paragraphs in each column.
- Chrome opened **ReMe-Guide.html** from D1. Both `click:620,115` and `click:710,115` changed the visible tab content.
