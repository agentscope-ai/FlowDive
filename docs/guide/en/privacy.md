# Data and permissions

Sharing a display lets FlowDive send screenshots to the selected model and execute actions that pass local checks. The app can type, click, use shortcuts and interact with terminals. A model can make mistakes. Start with a blank test document and keep private windows off that screen.

| Feature | Data path |
| --- | --- |
| Desktop | Swift sends the current frame to local Python. The selected DashScope model receives screenshots, conversation history, pointer information when available, and action receipts. Focus checks stay on the Mac. |
| Microphone | Local recognition processes audio on the Mac by default. Submitted transcripts go to the foreground model. Selecting cloud recognition streams microphone audio to DashScope. |
| Spoken replies | Off by default. When enabled, reply text goes to DashScope for speech synthesis, including replies to typed requests. |
| Background work | Off by default. Delegates can run commands, make network requests and read or write files with the Mac process’s permissions, without further approval. Access extends beyond the shared display and session directory. Session text, screenshots, file contents and tool output may reach the selected model. Compaction only reads snapshots. |

## Take control

Press **Esc** or click **Stop** to interrupt the foreground. An action already sent may have taken effect. Inspect the screen before repeating it. To stop a particular background task, cancel it from its card. Closing screen sharing stops foreground and background work. It cannot undo earlier input or retract data already sent.

## Local records

Sessions, screenshots, summaries and task files live in `~/.flowdive/` by default. They are stored in plain text and image files. Keep this directory private. Logs default to `~/Library/Logs/FlowDive/`. Do not attach raw logs, transcripts, screenshots, session folders or your `.env` to public reports.

After quitting the app, review the session folders before removing any you no longer need. Back up deliverables you want to keep. See [private reporting](../../../SECURITY.md).
