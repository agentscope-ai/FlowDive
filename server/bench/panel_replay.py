"""Compare offscreen AppKit target checks without ever sending a desktop event."""

import json
from time import perf_counter as clock

from bench.mac_panel import Panel, center
from bench.overlap import ms


def trial(panel, other, blue, case):
    panel.reset(blue)
    other.reset(blue)
    panel.window.makeFirstResponder_(panel.buttons[0])
    other.window.makeFirstResponder_(other.buttons[0])
    ticket = panel.ticket()
    before = panel.frame()
    target = panel
    command = f"click:{320 + 640 * blue},368"
    if case == "focus":
        if not panel.window.makeFirstResponder_(panel.buttons[1]):
            raise ValueError("Unable to move the first responder")
    if case == "twin":
        target = other
    if case == "swap":
        panel.reset(1 - blue)
    if case == "repeat":
        if panel.fire(command, "stop", ticket) != "sent":
            raise ValueError("First dispatch failed")
    previous = target.target.calls
    start = clock()
    current = target.ticket()
    native = ticket == current
    checked = clock()
    pixels = target.frame()
    scanned = clock()
    same = before == pixels
    if case == "focus" and (ticket[2] == current[2] or ticket[:2] != current[:2]):
        raise ValueError("Focus did not change in the original window")
    if case == "twin" and ticket[1] == current[1]:
        raise ValueError("Expected distinct window numbers")
    if case in ("focus", "twin") and not same:
        raise ValueError("Controls must remain visually identical")
    outcome = target.fire(command, "stop", ticket)
    count = target.target.calls - previous
    if case == "valid":
        if count != 1 or outcome != "sent" or max(center(target.frame(), blue)) >= 40:
            raise ValueError("Missing valid dispatch or repaint")
    elif count or outcome != "stale":
        raise ValueError("Stale target accepted")
    return dict(
        case=case,
        blue_side=blue,
        visual_match=int(same),
        native_match=int(native),
        window_match=int(ticket[1] == current[1]),
        focus_match=int(ticket[2] == current[2]),
        guard_us=round((checked - start) * 1e6, 2),
        capture_ms=ms(scanned, checked),
        callbacks=count,
    )


def main():
    panel, other = Panel(), Panel()
    try:
        for i in range(6):
            for kind in ("valid", "focus", "twin", "swap", "repeat"):
                row = trial(panel, other, i % 2, kind)
                print(json.dumps(dict(rep=i, **row)), flush=True)
    finally:
        panel.close()
        other.close()


if __name__ == "__main__":
    main()
