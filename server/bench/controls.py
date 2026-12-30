"""Serial A/A and A/B replay against an isolated FD_BENCH_CONTROLS instance."""

import argparse
import csv
import json
import os
import re
from pathlib import Path
from time import perf_counter_ns as clock

import httpx

import smoke


def classify(answer, expected):
    normalized = answer.strip().lower()
    if normalized == expected:
        return "exact"
    words = re.findall(r"[a-z]+", normalized)
    if not normalized:
        return "empty"
    if words == [expected]:
        return "format"
    if words and set(words) == {expected}:
        return "repeat"
    if expected in words:
        return "extra"
    return "other"


def probe(trace, scope, messages, expected, trial):
    trace.seek(0, 2)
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
    first = usage = finish = None
    answer = ""
    start = clock()
    req = smoke.client.build_request(
        "POST", "/v1/chat/completions", json=body, headers=headers
    )
    response = smoke.client.send(req, stream=True)
    try:
        for event in smoke.events(response):
            if event.get("usage"):
                usage = event["usage"]
            for choice in event.get("choices", []):
                answer += choice["delta"].get("content") or ""
                if first is None and answer:
                    first = clock()
                if choice.get("finish_reason"):
                    finish = choice["finish_reason"]
    finally:
        response.close()
    done = clock()
    if not usage or finish not in ("length", "stop"):
        raise ValueError("Incomplete response")
    data = {}
    for name, begin, end, value in csv.reader(trace):
        if name in (
            "checked",
            "segments",
            "piece_tokens",
            "hits",
            "saved_tokens",
            "trial",
            "render",
            "encode_chat_segments",
        ):
            if name in data or not start <= int(begin) <= int(end) <= done:
                raise ValueError(f"Invalid event {name}")
            data[name] = ((int(end) - int(begin)) / 1e6, int(value))
    if data["trial"][1] != trial:
        raise ValueError("Unmatched group")
    mode = (
        "ref"
        if trial == 0
        else ("aa2" if trial % 4 in (2, 3) else "aa1")
        if trial <= 12
        else "reuse"
        if trial % 4 in (2, 3)
        else "full"
    )
    if (mode == "reuse") != (data["hits"][1] > 0):
        raise ValueError("Unexpected cache hit")
    return dict(
        trial=trial,
        mode=mode,
        size=len(req.content),
        tokens=usage["prompt_tokens"],
        cached=usage["prompt_tokens_details"]["cached_tokens"],
        generated=usage["completion_tokens"],
        outcome=classify(answer, expected),
        starts_expected=int(answer.strip().lower().startswith(expected)),
        finish=finish,
        images=data["checked"][1],
        verify_ms=round(data["checked"][0], 3),
        render_ms=round(data["render"][0], 3),
        encode_ms=round(data["encode_chat_segments"][0], 3),
        first_ms=round((first - start) / 1e6, 3) if first is not None else None,
        done_ms=round((done - start) / 1e6, 3),
        **{k: data[k][1] for k in ("segments", "hits", "piece_tokens", "saved_tokens")},
    )


def measure(trace, case, scope, history, content, expected, frame_id=None, count=37):
    meta = dict(model=smoke.MODEL, messages=history, reasoning_effort="none")
    if frame_id:
        meta.update(prefill="image_end", frame_id=frame_id)
    else:
        meta.update(prefill="history_end", reason="resume")
    warm = smoke.observe(scope, meta, smoke.picture(expected) if frame_id else None)
    messages = history + [dict(role="user", content=content)]
    for i in range(count):
        row = probe(trace, scope, messages, expected, i)
        print(
            json.dumps(dict(case=case, prior=warm["cached_tokens"], **row)), flush=True
        )


def text_case(trace, blocks, kind):
    scope = smoke.ident()
    n = 2112 * blocks + 24 if blocks else 1000
    filler = " example" * n
    if kind == "varied":
        sequence = " apple house dog book one two three four"
        filler = sequence * (n // 8) + " apple" * (n % 8)
    history = [
        dict(role="system", content="Reply with the word green."),
        dict(role="user", content=filler),
        dict(role="assistant", content="green"),
    ]
    instruction = "Say green."
    if kind == "only":
        instruction = "Only green."
    if kind == "strict":
        instruction = "Output exactly one lowercase word, green. No other text."
    measure(trace, f"{kind}_{blocks}", scope, history, instruction, "green")
    close(scope)


def frame_message(fid):
    return [
        dict(type="image_url", image_url=None, uuid=fid),
        dict(type="text", text="What color is the rectangle in this screenshot?"),
    ]


def screens(trace, count):
    if not 1 <= count <= 32:
        raise ValueError("Expected 1 to 32 screenshots")
    scope = smoke.ident()
    history = [
        dict(
            role="system",
            content="Answer with only the English color of the latest rectangle.",
        )
    ]
    for i in range(count - 1):
        fid = smoke.ident()
        color = ("red", "blue", "green", "yellow")[i % 4]
        smoke.observe(
            scope,
            dict(model=smoke.MODEL, frame_id=fid, prefill="none"),
            smoke.picture(color),
        )
        history.extend(
            [
                dict(role="user", content=frame_message(fid)),
                dict(role="assistant", content=color),
            ]
        )
    for color in ("green", "blue", "red"):
        fid = smoke.ident()
        measure(
            trace,
            f"screens_{count}_{color}",
            scope,
            history,
            frame_message(fid),
            color,
            fid,
        )
    close(scope)


def close(scope):
    smoke.client.delete(
        "/scopes/" + scope, headers=smoke.headers(scope, smoke.ident())
    ).raise_for_status()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "kind", choices=["repeat", "strict", "varied", "only", "screens"]
    )
    parser.add_argument("sizes", type=int, nargs="+")
    args = parser.parse_args()
    smoke.session = smoke.ident()
    with (
        httpx.Client(
            base_url="http://127.0.0.1:" + os.getenv("PORT", "18843"),
            headers={"Authorization": "Bearer " + os.environ["VLLM_API_KEY"]},
            timeout=900,
            trust_env=False,
        ) as smoke.client,
        Path(os.environ["FD_BENCH_TRACE"]).open() as trace,
    ):
        smoke.client.get("/health").raise_for_status()
        for size in args.sizes:
            if args.kind == "screens":
                screens(trace, size)
            elif 0 <= size <= 473:
                text_case(trace, size, args.kind)
            else:
                parser.error("Invalid block count")


if __name__ == "__main__":
    main()
