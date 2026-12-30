"""Deterministic panel and speech replay plan."""

import random


def plan(refresh=False, pilot=False):
    cases = []
    rng = random.Random(517)
    for rep in range(4):
        group = [
            (mode, size, rep % 2, 0, "stable", rep == 0)
            for mode in ("direct", "none", "image_end")
            for size in ("short", "cross")
        ]
        rng.shuffle(group)
        cases.extend(group)
    cases.extend(
        [
            ("image_end", "short", i % 2, gap, "correction", False)
            for i, gap in enumerate((200, 500, 500, 500, 500, 700, 700, 700))
        ]
    )
    cases.extend([("image_end", "short", i, 0, "changed", False) for i in range(2)])
    offset = 5170000
    if refresh:
        offset = 5171000
        cases = [
            ("image_end", "short", i % 2, gap, "refresh", False)
            for i, gap in enumerate((500, 500, 700, 700, 900, 900, 900, 900))
        ]
    if pilot:
        offset = 5179000
        cases = [
            ("image_end", "short", 0, 0, "stable", True),
            ("none", "cross", 1, 500, "correction", False),
        ]
    return offset, cases
