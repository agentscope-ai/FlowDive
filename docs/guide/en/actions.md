# Action reference

Tell FlowDive “Enter 12 in the quantity field.” The **15 verbs** below help you read Fast’s output and session history. Each step contains one command on one line. Clicking the field and typing after checking a fresh screenshot takes two steps. The [parser](../../../agent/src/flowdive/components/foreground/commands.py) rejects a multi-line response in full.

## Open apps and point at targets

| Example | Effect |
| --- | --- |
| `open:Microsoft Word` | Open or activate an app. Also accepts a complete HTTP(S) URL, an absolute path or a path starting with `~/` |
| `show:832,210` | Briefly circle a target without moving the pointer. A successful highlight ends the turn |
| `click:832,210` | Left-click with no suffix. Append `,right` for a right-click or `,double` for a double-click |
| `hover:832,210` | Move the pointer over a target |
| `drag:120,80->420,260` | Drag between two points. Both must be in the frame |
| `scroll:832,210,down` | Scroll down at the given point. Use `up` for the opposite direction |

Use integer pixels in the **latest screenshot**. The origin is `0,0` at the top left. X increases to the right and Y downwards. The bottom right of a 1280 × 736 frame is `1279,735`. Locate the target again after switching windows. The arrow tip and `cursor` report the pointer position at capture time.

Prefer the app’s full name. If `open` returns `app_not_found`, check the name. For `app_ambiguous`, compare the candidates with the request and ask if the target is still unclear.

## Keys and text

| Example | Effect |
| --- | --- |
| `key:cmd+shift+p` | Send a shortcut. Use `key:return` for Return alone |
| `type:"First line\nSecond line"` | Enter two lines in the focused control without a trailing Return |

- **Keys** use lowercase names. Place any of `cmd`, `ctrl`, `shift`, `alt` and `fn` before one main key, each modifier at most once. The main key can be a letter, digit, `f1` through `f12` or a named key in the [Mac key map](../../../macos/FlowDive/Desktop/Input.swift).
- **Text** must be a nonempty JSON string. Spaces inside the quotes are preserved. Use `\n` for a line break and `\"` for a double quote. Once the quantity field has focus, use `type:"12"`. When filling a template, use the source values. Check the source and ask if a required value is missing.

## Reply, delegate and finish

| Example | Effect |
| --- | --- |
| `say:The lowest total is $540.` | Display an answer and finish the turn by default |
| `ask:Which purchase form should I fill in?` | Ask for missing information and await a reply |
| `delegate:Compare delivered prices` | Register a background task. A short request can also list, revise or cancel tasks |
| `wait` or `wait:D1` | Wait 0.5 seconds and observe again, or wait for registered task D1 |
| `hold` | Pause the foreground task. The user can choose **Resume** |
| `stop` | Cancel the current foreground task. Input already sent may still take effect |
| `done` | The requested actions are complete. Finish the turn by default |

`[task D1 registered]` means the task has been accepted. Take the ID from that receipt and wait only when the result is needed and no independent work remains. [Follow a background task](tasks.md).

Fast runs alone by default. A reply needs no extra `done`. With extra review enabled, both `say` and `done` trigger a Slow check. [Read the role prompts](prompts.md).

## Read an action receipt

| Receipt | What to check next |
| --- | --- |
| `sent` | The Mac sent the input. Look at a fresh screenshot to verify that the quantity field shows `12` |
| `not_run` | No input went out. Check the reason. For example, `target_changed` calls for locating the target again |
| `unknown` | Dispatch began and the action may be partially complete. FlowDive pauses by default. Inspect the screen before retrying |

If the interface is still updating, the [foreground prompt](../../../agent/src/flowdive/builtin/prompts/en/foreground.md) calls for `wait` and advises against retrying or changing tactics within one second of the last input. After a save shortcut, check for dialogs and errors. [See interruptions and recovery](workflow.md).

## Parse a click offline

After [installing the dependencies](start.md) in `.venv`, run this from the repository root. It checks syntax and coordinates without contacting a model or moving the pointer.

```bash
.venv/bin/python - <<'PY'
from flowdive.components.foreground.commands import parse_output

line, action = parse_output("click: 7, 21", width=1280, height=736)
assert line == "click:7,21"
assert (action.x, action.y, action.button) == (7, 21, "left")
print(action.model_dump(exclude_none=True))
PY
```

The result includes `'button': 'left'`. Changing the X coordinate to `1280` raises `out_of_bounds`. See the [parser tests](../../../agent/tests/test_commands.py) for more edge cases.
