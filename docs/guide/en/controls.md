# Control the Mac

## Choose a display

Start a session from the bird in the menu bar. Open the display button on the floating bar and share the display containing your task. Screen Recording lets the app observe that display. Accessibility permits input. A shared display can include multiple windows and notifications. Read [data and permissions](privacy.md) first.

Click the middle of the bar to type. Try “Point to the File menu” with a blank TextEdit window. A ring identifies the location. A request to click instead can change the document. Check the screen before asking the agent to repeat an action.

## Talk or type

| Setting | What changes |
| --- | --- |
| Local recognition | Run `make models` once. Silero detects speech and SenseVoice recognizes the audio on your Mac. Submitted text goes to the model. |
| Cloud recognition | DashScope receives streaming microphone audio. |
| Read replies aloud | When enabled, DashScope synthesizes the answer, even for a typed request. |

When a new utterance begins, FlowDive pauses pending foreground work. Wait for the final instruction to appear and check the current screen. If you need an immediate stop, press **Esc**.

## Move the bar and take over

Drag the center of the floating bar to the right edge. Hover over the compact bird to expand it. Drag it back into the display to undock.

- **Pause foreground input** with Esc or the stop control. A keystroke already sent can still take effect.
- **Cancel one job** from its [task card](tasks.md). Other jobs can finish independently.
- **End sharing** to stop work associated with the shared screen. Review the screen before starting again.

## Resume a session

Open History in the menu bar and review the previous instructions and results. Opening another session ends the current one and stops its background tasks. Select a display and give a new instruction to continue. Verify the current app and file even if the conversation mentions an older window.
