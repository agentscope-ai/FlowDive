"""Only a completed response can produce a command. Speech previews have no action authority."""

import json
import re
from urllib.parse import urlsplit

from ...schema import Action

_MODIFIERS = {"cmd", "shift", "ctrl", "alt", "fn"}
_KEYS = {
    "grave",
    "minus",
    "equal",
    "bracketleft",
    "bracketright",
    "backslash",
    "comma",
    "period",
    "slash",
    "semicolon",
    "quote",
    "return",
    "tab",
    "space",
    "delete",
    "escape",
    "forwarddelete",
    "left",
    "right",
    "up",
    "down",
    "home",
    "end",
    "pageup",
    "pagedown",
}
_POINT = r"([0-9]+),([0-9]+)"
_POINTER = {
    "show": _POINT,
    "hover": _POINT,
    "click": _POINT + r"(?:,(right|double))?",
    "scroll": _POINT + r",(up|down)",
    "drag": _POINT + "->" + _POINT,
}


class CommandError(ValueError):
    """Only fixed reason codes and descriptions can leave the parser."""

    def __init__(self, reason: str, zh: str, en: str):
        super().__init__(reason)
        self.reason = reason
        self.description = (zh, en)


def _pointer(verb: str, arg: str, width: int, height: int) -> Action:
    match = re.fullmatch(_POINTER[verb], arg)
    if not match:
        raise CommandError("invalid_pointer", "坐标或指针参数格式有误", "Invalid pointer arguments")

    def point(i: int) -> tuple[int, int]:
        try:
            x, y = int(match[i]), int(match[i + 1])
        except ValueError:
            raise CommandError("invalid_pointer", "坐标数值过长", "Coordinate too long") from None
        if x >= width or y >= height:
            raise CommandError("out_of_bounds", "坐标超出截图范围", "Point outside the current frame")
        return x, y

    x, y = point(1)
    if verb == "drag":
        x2, y2 = point(3)
        return Action(verb="drag", x=x, y=y, x2=x2, y2=y2)
    if verb == "click":
        return Action(verb="click", x=x, y=y, button=match[3] or "left")
    if verb == "scroll":
        return Action(verb="scroll", x=x, y=y, direction=match[3])
    return Action(verb=verb, x=x, y=y)


def _key(value: str) -> bool:
    *modifiers, key = value.split("+")
    return (
        len(modifiers) == len(set(modifiers))
        and set(modifiers) <= _MODIFIERS
        and (key in _KEYS or bool(re.fullmatch(r"[a-z0-9]|f(?:[1-9]|1[0-2])", key)))
    )


def _open_target(text: str) -> bool:
    if text.startswith(("/", "~/")):
        return True
    if ":" not in text:
        return "/" not in text and "\\" not in text
    url = urlsplit(text)
    return (
        url.scheme in ("http", "https")
        and bool(url.hostname)
        and url.username is None
        and url.port != 0
        and not re.search(r"[\s\\]", text)
    )


class SpeechPreview:
    """Expose only monotonically growing sentence prefixes for a single say/ask response."""

    def __init__(self):
        self.line = ""
        self.sent = 0
        self.disabled = False

    def feed(self, delta: str) -> tuple[str, str] | None:
        if self.disabled:
            return None
        self.line += delta
        if len(self.line) < 4:
            return None
        if not self.line.startswith(("say:", "ask:")):
            self.disabled = True
            return None
        text = self.line[4:]
        if text[:1].isspace() or re.search(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff]", text):
            self.disabled = True
            return None
        end = self.sent
        for match in re.finditer(r"[。！？!?]|\.(?=\s)", text[self.sent :]):
            end = self.sent + match.end()
        if end > self.sent:
            self.sent = end
            return self.line[:3], text[:end]
        return None


def parse_command(line: str, width: int, height: int) -> Action:
    """Parse a complete model output without dispatching it."""
    return parse_output(line, width, height)[1]


def parse_output(line: str, width: int, height: int) -> tuple[str, Action]:
    """Return the same command for both history and execution. Never select a line from a list."""
    line = line.removesuffix("\r\n") if line.endswith("\r\n") else line.removesuffix("\n")
    if not line.strip(" ") or re.search(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff]", line):
        raise CommandError("invalid_line", "需要完整的单行指令", "Expected a single complete command")
    verb, sep, arg = line.partition(":")
    verb = verb.strip(" ")
    if not sep:
        if verb in {"wait", "hold", "stop", "done"}:
            return verb, Action(verb=verb)
        raise CommandError(
            "missing_separator", "指令缺少冒号或不支持该动作", "Missing colon or unsupported command"
        )
    # Spaces inside names, numbers and text payloads are significant.
    if " " in arg and (verb in _POINTER or verb == "key"):
        arg = re.sub(r" *(,|->|\+) *", r"\1", arg.strip(" "))
    elif verb in {"type", "wait"}:
        arg = arg.strip(" ")
    if not arg:
        raise CommandError("missing_argument", "指令缺少参数", "Missing command argument")
    if arg.strip() != arg:
        raise CommandError("invalid_spacing", "参数首尾存在多余空白", "Unexpected whitespace around argument")
    return f"{verb}:{arg}", _action(verb, arg, width, height)


def _action(verb: str, arg: str, width: int, height: int) -> Action:
    if verb in _POINTER:
        return _pointer(verb, arg, width, height)
    match verb:
        case "type":
            if arg.startswith('"'):
                try:
                    value = json.loads(arg)
                except json.JSONDecodeError:
                    value = None
                if value and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]", value):
                    return Action(verb=verb, text=value)
            raise CommandError(
                "invalid_text", "输入内容需要有效的 JSON 字符串", "Expected a valid JSON string"
            )
        case "say" | "ask" | "delegate":
            return Action(verb=verb, text=arg)
        case "wait":
            if re.fullmatch(r"D[1-9][0-9]{0,9}", arg):
                return Action(verb=verb, text=arg)
            raise CommandError("invalid_task", "等待的任务编号有误", "Invalid task ID")
        case "key":
            if _key(arg):
                return Action(verb=verb, text=arg)
            raise CommandError("unsupported_key", "按键名称不受支持", "Unsupported key combination")
        case "open":
            try:
                if _open_target(arg):
                    return Action(verb=verb, text=arg)
            except ValueError:
                pass
            raise CommandError("invalid_target", "打开目标格式有误", "Invalid open target")
    raise CommandError("unsupported_command", "不支持该动作或参数", "Unsupported command or arguments")
