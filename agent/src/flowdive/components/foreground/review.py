"""Review a bounded slice of the current task without tools or action authority."""

from collections import deque

from pydantic import ValidationError

from ...diagnostics import log
from ...schema import Event, Review
from ..inference import InferenceError

SUMMARY_AFTER_IMAGES = 32


def repeated(actions: deque[str]) -> bool:
    steps = list(actions)
    return any(steps[-n:] == steps[-2 * n : -n] for n in range(1, min(3, len(steps) // 2) + 1))


def evidence(history: list[Event], start: int) -> list[Event]:
    """Keep every view in this turn and only relevant text from earlier turns."""
    # For a long turn, prefer a committed summary if available. Never trigger one here.
    turn = history[start - 1 :]
    long_turn = sum(e.image is not None for e in turn) > SUMMARY_AFTER_IMAGES
    summary = next(
        (e for e in reversed(history) if e.kind == "summary" and (long_turn or e.through < start)),
        None,
    )
    through = summary.through if summary else 0
    selected = [summary] if summary else []
    for event in history[through : start - 1]:
        dialogue = event.kind == "assistant" and (
            event.text.startswith(("ask:", "say:")) or event.text in {"hold", "stop", "done"}
        )
        if dialogue or event.kind in {"user", "task", "result", "interrupted"}:
            selected.append(event.without_image())

    for event in turn:
        if event.kind == "summary":
            continue
        if event.seq > through:
            selected.append(event)
        elif event.kind == "user":
            # Preserve the exact request even when the summary covers its screenshot.
            selected.append(event.without_image())
    return selected


async def evaluate(inference, model, messages: list[dict], reason: str, proposal: str) -> Review:
    request = {
        "role": "user",
        "content": (
            f"[review reason] {reason}\n[proposal] {proposal}\n"
            "Return only a JSON object with evidence, verdict and next_action_plan."
        ),
    }
    raw, _ = await inference.generate(model, [*messages, request], review=True)
    try:
        result = Review.model_validate_json(raw)
    except ValidationError as exc:
        code = exc.errors(include_input=False, include_context=False)[0]["type"]
        log("review.invalid", level="info", code=code, chars=len(raw))
        raise InferenceError("invalid_review") from None
    log("review.result", level="info", reason=reason, state=result.verdict)
    return result
