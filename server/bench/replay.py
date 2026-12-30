"""Serial synthetic HTTP replay on the same Linux host as fd_timing."""

import argparse
import json
import os
from time import perf_counter_ns as clock

import httpx

import smoke


def record(messages, scope):
    body = dict(
        model=smoke.MODEL,
        messages=messages,
        reasoning_effort="none",
        temperature=0,
        stream=True,
        stream_options={"include_usage": True},
        max_tokens=32,
        n=1,
    )
    headers = smoke.headers(scope, smoke.ident())
    answer, first, usage = "", None, None
    start = clock()
    req = smoke.client.build_request(
        "POST", "/v1/chat/completions", json=body, headers=headers
    )
    built = clock()
    response = smoke.client.send(req, stream=True)
    try:
        for data in smoke.events(response):
            if data.get("usage"):
                usage = data["usage"]
            for choice in data.get("choices", []):
                answer += choice["delta"].get("content") or ""
                if answer and first is None:
                    first = clock()
    finally:
        response.close()
    finish = clock()
    if usage is None or first is None:
        raise ValueError("Missing content or usage")
    return dict(
        start=start,
        built=built,
        first=first,
        finish=finish,
        size=len(req.content),
        tokens=usage["prompt_tokens"],
        cached=usage["prompt_tokens_details"]["cached_tokens"],
        generated=usage["completion_tokens"],
        correct=int(answer.strip().lower() == "green"),
    )


def run(case, blocks, repeats):
    scope = smoke.ident()
    # Account for the pinned template, two 920-token images and the final question.
    overhead = 1915 if case == "images" else 50
    n = 2112 * blocks + 74 - overhead if blocks else 1000
    history = [
        {"role": "system", "content": "Reply with the word green."},
        {"role": "user", "content": " example" * n},
        {"role": "assistant", "content": "green"},
    ]
    meta = dict(model=smoke.MODEL, messages=history, reasoning_effort="none")
    jpeg = None
    if case == "images":
        old, latest = smoke.ident(), smoke.ident()
        smoke.observe(
            scope,
            dict(model=smoke.MODEL, frame_id=old, prefill="none"),
            smoke.picture("red"),
        )

        def image(fid):
            return dict(type="image_url", image_url=None, uuid=fid)

        history[0]["content"] = "Name the latest rectangle color in English. One word."
        history += [
            dict(
                role="user", content=[image(old), dict(type="text", text="What color?")]
            ),
            dict(role="assistant", content="red"),
        ]
        jpeg = smoke.picture("green")
        meta.update(prefill="image_end", frame_id=latest)
        instruction = [image(latest), dict(type="text", text="What color?")]
    else:
        meta.update(prefill="history_end", reason="resume")
        instruction = "Say green."
    before = clock()
    warm = smoke.observe(scope, meta, jpeg)
    elapsed = (clock() - before) / 1e6
    messages = history + [dict(role="user", content=instruction)]
    for trial in range(repeats + 1):
        row = record(messages, scope)
        print(
            json.dumps(
                dict(
                    case=case,
                    blocks=blocks,
                    trial=trial,
                    prefix=warm["prefix_tokens"],
                    prior=warm["cached_tokens"],
                    warm_ms=round(elapsed, 3),
                    **row,
                )
            ),
            flush=True,
        )
    smoke.client.delete(
        "/scopes/" + scope, headers=smoke.headers(scope, smoke.ident())
    ).raise_for_status()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=["text", "images"])
    parser.add_argument("--blocks", nargs="+", type=int)
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    smallest = int(args.case == "images")
    groups = args.blocks or [0, 1, 5, 47, 189, 473][smallest:]
    if args.repeats < 1 or not all(smallest <= n <= 473 for n in groups):
        parser.error("Out of range")
    smoke.session = smoke.ident()
    with httpx.Client(
        base_url="http://127.0.0.1:" + os.getenv("PORT", "18843"),
        headers={"Authorization": "Bearer " + os.environ["VLLM_API_KEY"]},
        timeout=900,
        trust_env=False,
    ) as smoke.client:
        smoke.client.get("/health").raise_for_status()
        for blocks in groups:
            run(args.case, blocks, args.repeats)
        # Drain the preceding step's deferred device events.
        record([dict(role="user", content="Say green.")], smoke.ident())


if __name__ == "__main__":
    main()
