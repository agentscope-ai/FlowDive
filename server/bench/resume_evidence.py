"""Recreate the first old-color error in new scopes without the 440K active branch."""

import os
import random

import httpx

import smoke
from bench.context_switch import chat, log, system, user, warm
from bench.prefill_yield import scenario
from bench.resume_prefill import PLANS, QUESTION, Rebuild, edits


def probe(scope, plan):
    _, candidate, final, _ = scenario(scope, 522, False, include_id=True)
    tag = PLANS.index("fixed")
    base = system(f"522000{tag}09") + candidate
    rebuild = Rebuild(base, "fixed")
    anchor = rebuild.full
    if plan == "late_reference":
        # Move the standalone evidence only, keeping the chronological recent turns intact.
        anchor = anchor[:3] + anchor[5:] + anchor[3:5]
    steps = []
    if plan == "fixed":
        while item := rebuild.next_step():
            result = warm(item[0], scope)
            rebuild.record(item, result)
            steps.append(result)
    elif plan == "whole":
        steps.append(warm(anchor, scope))
    elif plan not in ("cold", "late_reference"):
        raise ValueError(plan)
    corrections, _, _ = edits(0, tag)
    for message in corrections:
        anchor = anchor + [message, dict(role="assistant", content="hold")]
    answer, stats = chat(anchor + [user(QUESTION, final["red"])], scope, 80)
    expected = "FD-C85F48|11300|12120|D8|hold|red|red|松树|月亮"
    return dict(
        steps=steps,
        answer=answer,
        correct=answer == expected and stats["stop"] == "stop",
        **stats,
    )


def main():
    rng = random.Random(522)
    with httpx.Client(
        base_url="http://127.0.0.1:" + os.environ["PORT"],
        headers={"Authorization": "Bearer " + os.environ["VLLM_API_KEY"]},
        timeout=360,
        trust_env=False,
    ) as smoke.client:
        for rep in range(3):
            plans = ["cold", "whole", "fixed", "late_reference"]
            rng.shuffle(plans)
            for plan in plans:
                scope, smoke.session = smoke.ident(), smoke.ident()
                try:
                    log("probe", rep=rep, plan=plan, **probe(scope, plan))
                finally:
                    smoke.client.delete(
                        "/scopes/" + scope, headers=smoke.headers(scope, smoke.ident())
                    ).raise_for_status()


if __name__ == "__main__":
    main()
