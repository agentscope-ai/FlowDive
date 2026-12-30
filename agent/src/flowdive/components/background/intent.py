"""Match explicit task edits against the user's words, never against a generated hint alone."""

import re

_CANCEL = r"(?:取消|停止|终止|停掉|(?:cancel|stop|abort)\s+)"
_UPDATE = r"(?:修改|更新|调整|重做|(?:update|revise|change|redo)\s+)"
_NAME = r"(?P<name>[\w \-]{2,120}?)"
_REQUESTS = {
    "cancel": (
        rf"{_CANCEL}\s*{_NAME}",
        rf"(?:把|将)\s*{_NAME}\s*{_CANCEL}",
    ),
    "update": (
        rf"(?:把|将)?\s*{_NAME}\s*(?:改成|改为|换成|调整为|更新为)\s*.+",
        rf"{_UPDATE}\s*{_NAME}(?:(?:为|成|至|\s+to\s+).+)?",
    ),
}


def _contains(title: str, name: str) -> bool:
    """Do not match partial English words, embedded numbers or task IDs."""
    return bool(re.search(r"(?<![a-zA-Z0-9])" + re.escape(name) + r"(?![a-zA-Z0-9])", title, re.IGNORECASE))


def _name(text: str) -> str:
    return re.sub(r"(?:的?任务|\s+task)$", "", text.strip(), flags=re.IGNORECASE).strip()


def explicit_target(text: str, action: str, subject: str, titles: dict[str, str]) -> str | None:
    """Return one task ID or ask for clarification. Unknown sentence forms fail closed."""
    text = text.strip().rstrip("。.!！").strip()
    if not 2 <= len(subject) <= 120 or re.search(r"[\r\n]", text):
        return None
    # Only a positive imperative can authorize an edit. A keep clause cannot supply its subject.
    keep = re.fullmatch(r"(?:保留|keep\s+)([\w \-]{2,120})[,，]\s*(.+)", text, re.IGNORECASE)
    if keep:
        text = keep[2]
    text = re.sub(r"^(?:请|麻烦|please\s+)?(?:帮我)?(?:只|only\s+)?\s*", "", text, flags=re.IGNORECASE)
    if re.search(
        r"[，,。；;!?！？]|不要|不用|别|撤回|不再|是否|\b(?:not|never|unless|if)\b", text, re.IGNORECASE
    ):
        return None
    for pattern in _REQUESTS[action]:
        match = re.fullmatch(pattern, text, re.IGNORECASE)
        if match:
            break
    else:
        return None
    name = match["name"].strip()
    if subject not in name or re.search(r"^(?:那|这|它|the other\b)", name, re.IGNORECASE):
        return None
    name, subject = _name(name), _name(subject)
    if len(subject) < 2 or subject not in name:
        return None
    if re.fullmatch(r"D\d+", name, re.IGNORECASE):
        target = name.upper() if subject.casefold() == name.casefold() else None
    else:
        if re.search(r"D\d+", name, re.IGNORECASE):
            return None
        matches = [task for task, title in titles.items() if _contains(title, subject)]
        target = matches[0] if len(matches) == 1 and _contains(titles[matches[0]], name) else None
    if target not in titles:
        return None
    if keep:
        preserved = _name(keep[1])
        if len(preserved) < 2 or preserved.upper() == target or _contains(titles[target], preserved):
            return None
    return target
