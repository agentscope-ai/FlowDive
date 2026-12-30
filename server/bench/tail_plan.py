"""A single extra observation after the cloud speech-stop event, before ASR final."""

import random

ARMS = ("adaptive", "once", "selective")
EXTRA = ("post", "double")


def frame_times(scene, stop, original):
    if scene == "post":
        return (0, stop + 50)
    if scene == "double":
        return (0, stop - 30, stop + 50)
    return original[scene]


def allow(policy, used, updates, long_prefix, quiet_ms):
    if policy == "adaptive" or used or not updates:
        return False
    if policy == "once":
        return True
    if policy != "selective":
        raise ValueError("Unknown tail policy")
    burst = len(updates) >= 2 and updates[-1] - updates[-2] < quiet_ms
    return long_prefix and not burst


def groups(sizes, scenes):
    rng = random.Random(812)
    order = list(ARMS)
    rng.shuffle(order)
    for rep in range(3):
        cases = [(size, scene) for size in sizes for scene in (*scenes, *EXTRA)]
        rng.shuffle(cases)
        # Each policy is first, middle and last exactly once.
        for mode in order[rep:] + order[:rep]:
            yield rep, mode, cases
