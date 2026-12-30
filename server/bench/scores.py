"""Native vLLM diagnostic. Only the first-token scores on synthetic inputs are kept."""

import argparse
import json
import os
import secrets
from pathlib import Path

import httpx

import smoke
from controls import classify, close


def scores(trace, blocks, instruction, case):
    scope = smoke.ident()
    n = 2112 * blocks + 24 if blocks else 1000
    history = [
        dict(role="system", content="Reply with the word green."),
        dict(role="user", content=" example" * n),
        dict(role="assistant", content="green"),
    ]
    smoke.observe(
        scope,
        dict(
            model=smoke.MODEL,
            messages=history,
            reasoning_effort="none",
            prefill="history_end",
            reason="resume",
        ),
    )
    body = dict(
        model=smoke.MODEL,
        messages=history + [dict(role="user", content=instruction)],
        temperature=0,
        reasoning_effort="none",
        max_tokens=32,
        logprobs=True,
        top_logprobs=2,
    )
    for i in range(12):
        isolated = case == "cache" and i % 4 in (1, 2)
        if isolated:
            body["cache_salt"] = secrets.token_urlsafe(32)
        else:
            body.pop("cache_salt", None)
        trace.seek(0, 2)
        response = smoke.client.post("/v1/chat/completions", json=body)
        response.raise_for_status()
        payload = response.json()
        cache = {}
        if case == "cache":
            cached = payload["usage"]["prompt_tokens_details"]["cached_tokens"]
            if cached != (0 if isolated else blocks * 2112):
                raise ValueError(f"Unexpected cache match: {cached}")
            cache["cached"] = cached
        metrics = [s.split(",") for s in trace.read().splitlines()]
        if not any(s[0] == "checked" for s in metrics) or not any(
            s[0] == "hits" and s[3] == "0" for s in metrics
        ):
            raise ValueError("Expected an uncached tokenization and verified inputs")
        choice = payload["choices"][0]
        content = choice["message"]["content"] or ""
        first = choice["logprobs"]["content"][0]
        top = sorted(first["top_logprobs"], key=lambda t: t["logprob"], reverse=True)
        if (
            len(top) != 2
            or first["token"] != top[0]["token"]
            and top[0]["logprob"] != top[1]["logprob"]
        ):
            raise ValueError("Unexpected ranking")
        print(
            json.dumps(
                dict(
                    case=case,
                    blocks=blocks,
                    trial=i,
                    tokens=payload["usage"]["prompt_tokens"],
                    outcome=classify(content, "green"),
                    first_green=int(first["token"].strip().lower() == "green"),
                    top2_green=int(
                        any(t["token"].strip().lower() == "green" for t in top)
                    ),
                    gap=round(top[0]["logprob"] - top[1]["logprob"], 5),
                    best=round(top[0]["logprob"], 5),
                    **cache,
                )
            ),
            flush=True,
        )
    close(scope)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sizes", nargs="+", type=int)
    parser.add_argument("--cache", action="store_true")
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
        for n in args.sizes:
            if not 0 <= n <= 473:
                parser.error("Invalid block count")
            if args.cache:
                if n not in (1, 5, 47):
                    parser.error("Cache comparison supports blocks 1, 5 and 47")
                scores(trace, n, "Say green.", "cache")
                continue
            for case, instruction in [
                ("repeat", "Say green."),
                ("only", "Only green."),
                ("strict", "Output exactly one lowercase word, green. No other text."),
            ]:
                scores(trace, n, instruction, case)


if __name__ == "__main__":
    main()
