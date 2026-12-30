"""Replay synthetic screenshots only. Never execute generated actions."""

import argparse
import base64
from io import BytesIO
import json
import os
from statistics import median
from time import perf_counter
from uuid import uuid4

import httpx
from PIL import Image, ImageDraw

MODEL = "Qwen4-35B-A3B-FP8"


def ident():
    return str(uuid4())


def picture(color):
    image = Image.new("RGB", (1280, 736), "white")
    ImageDraw.Draw(image).rectangle((300, 100, 980, 636), fill=color)
    buf = BytesIO()
    image.save(buf, format="JPEG")
    return buf.getvalue()


def headers(scope, rid):
    return {"X-FD-Session": session, "X-FD-Scope": scope, "X-Request-Id": rid}


def group(scope, mode, color, *, long=False, times=None):
    fid = ident()
    jpeg = picture(color)
    history = [
        {
            "role": "system",
            "content": "Only name the rectangle color in English. " + ident(),
        }
    ]
    if long:
        # Cross the first cache block *inside* the image. The text alone cannot hit.
        history[0]["content"] += " example" * 1600
    meta = dict(model=MODEL, frame_id=fid, prefill=mode)
    if mode == "image_end":
        meta.update(messages=history, reasoning_effort="none")
    start = perf_counter()
    if mode != "native":
        observation = observe(scope, meta, jpeg)
        print(mode, "observe", observation, flush=True)
    part = {"type": "image_url", "image_url": None, "uuid": fid}
    if mode == "native":
        part["image_url"] = {
            "url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
        }
    prompt = history + [
        {"role": "user", "content": [part, {"type": "text", "text": "What color?"}]}
    ]
    before_chat = perf_counter()
    answer, usage = chat(prompt, scope if mode != "native" else None, times=times)
    if times is not None:
        times[-1] = (
            times[-1],
            round((before_chat - start) * 1000, 2),
            usage["prompt_tokens_details"]["cached_tokens"],
        )
    assert color in answer.lower(), answer
    if mode == "image_end":
        if long:
            assert usage["prompt_tokens_details"]["cached_tokens"] > 1600, usage
        assert observation["prefix_tokens"] <= usage["prompt_tokens"]
    return part, prompt


def chat(messages, scope=None, *, times=None):
    body = dict(
        model=MODEL,
        messages=messages,
        reasoning_effort="none",
        temperature=0,
        stream=True,
        stream_options={"include_usage": True},
        max_tokens=32,
        n=1,
    )
    started = perf_counter()
    answer, usage, first = "", None, None
    with client.stream(
        "POST",
        "/v1/chat/completions",
        json=body,
        headers=headers(scope, ident()) if scope else {},
    ) as response:
        for data in events(response):
            if data.get("usage"):
                usage = data["usage"]
            for choice in data.get("choices", []):
                answer += choice["delta"].get("content") or ""
                if answer and first is None:
                    first = round(1000 * (perf_counter() - started), 2)
    print("chat", dict(answer=answer, first_text_ms=first, usage=usage), flush=True)
    if times is not None:
        times.append(first)
    assert answer and usage
    return answer, usage


def events(response):
    if response.status_code != 200:
        raise RuntimeError(response.status_code, response.read()[:350])
    for line in response.iter_lines():
        if not line.startswith("data: "):
            continue
        if line == "data: [DONE]":
            return
        data = json.loads(line[6:])
        assert "error" not in data, data
        yield data
    raise AssertionError("stream ended without [DONE]")


def observe(scope, meta, jpeg=None):
    files = {"meta": (None, json.dumps(meta), "application/json")}
    if jpeg is not None:
        files["frame"] = ("screen.jpg", jpeg, "image/jpeg")
    rid = ident()
    with client.stream(
        "POST", "/observe", files=files, headers=headers(scope, rid)
    ) as response:
        results = list(events(response))
    expected = (
        ["completed"]
        if meta["prefill"] == "history_end"
        else ["frame_registered", "completed"]
    )
    assert [d["event"] for d in results] == expected
    assert all(d["request_id"] == rid for d in results)
    return results[-1]


def controls(scope):
    fid = ident()
    meta = dict(model=MODEL, frame_id=fid, prefill="none")
    data = picture("red")
    files = {
        "meta": (None, json.dumps(meta), "application/json"),
        "frame": ("a.jpg", data, "image/jpeg"),
    }
    with client.stream(
        "POST", "/observe", files=files, headers={"Authorization": "Bearer incorrect"}
    ) as resp:
        assert resp.status_code == 401
    item, prompt = group(scope, "image_end", "red", long=True)
    history = prompt + [
        {"role": "assistant", "content": "red"},
        {"role": "user", "content": " appendix" * 2000},
        {"role": "assistant", "content": "ok"},
    ]
    result = observe(
        scope,
        dict(
            model=MODEL,
            prefill="history_end",
            reason="resume",
            messages=history,
            reasoning_effort="none",
        ),
    )
    print("history_end observe", result)
    answer, usage = chat(
        history + [{"role": "user", "content": "What color was the rectangle?"}], scope
    )
    assert "red" in answer.lower()
    assert usage["prompt_tokens_details"]["cached_tokens"] > result["cached_tokens"]
    # Replacing the image under the same history must invalidate the block containing it.
    changed = ident()
    new_item = {
        "type": "image_url",
        "uuid": changed,
        "image_url": {
            "url": "data:image/jpeg;base64,"
            + base64.b64encode(picture("blue")).decode()
        },
    }
    prompt[-1]["content"][0] = new_item
    answer, usage = chat(prompt, scope)
    assert "blue" in answer.lower()
    check_replacement(prompt, usage)
    meta["frame_id"] = item["uuid"]
    files["meta"] = (None, json.dumps(meta), "application/json")
    files["frame"] = ("b.jpg", picture("blue"), "image/jpeg")
    assert (
        client.post(
            "/observe", files=files, headers=headers(scope, ident())
        ).status_code
        == 409
    )
    meta["prefill"] = "image_end"
    meta.update(messages=[history[0]], reasoning_effort="none")
    files = {"meta": (None, json.dumps(meta), "application/json")}
    assert (
        client.post(
            "/observe", files=files, headers=headers(ident(), ident())
        ).status_code
        == 409
    )
    print("auth, image replacement, conflict, isolation OK")


def interrupt(scope):
    rid = ident()
    body = dict(
        model=MODEL,
        messages=[
            {"role": "system", "content": "Count up to 5000."},
            {"role": "user", "content": "Begin."},
        ],
        reasoning_effort="none",
        temperature=0,
        stream=True,
        stream_options={"include_usage": True},
        max_tokens=3000,
    )
    h = headers(scope, rid)
    url = "/requests/" + rid
    with client.stream(
        "POST", "/v1/chat/completions", headers=h, json=body
    ) as response:
        assert response.status_code == 200
        sent = False
        for line in response.iter_lines():
            assert "[DONE]" not in line
            if (
                not sent
                and line.startswith("data: ")
                and json.loads(line[6:])["choices"][0]["delta"].get("content")
            ):
                assert (
                    client.delete(url, headers=headers(ident(), ident())).status_code
                    == 404
                )
                assert client.delete(url, headers=h).json()["state"] in (
                    "cancel_requested",
                    "cancelled",
                )
                sent = True
    assert sent and client.delete(url, headers=h).json()["state"] == "cancelled"
    assert client.post("/v1/chat/completions", headers=h, json=body).status_code == 409
    assert client.delete("/scopes/" + scope, headers=h).status_code == 204
    assert (
        client.post(
            "/v1/chat/completions", headers=headers(scope, ident()), json=body
        ).status_code
        == 410
    )
    print("abort, duplicate request, revocation OK")


def window(scope):
    history = [
        {"role": "system", "content": "Reply with the word green."},
        {"role": "user", "content": " example" * 999000},
        {"role": "assistant", "content": "green"},
    ]
    result = observe(
        scope,
        dict(
            model=MODEL,
            prefill="history_end",
            messages=history,
            reasoning_effort="none",
            reason="resume",
        ),
    )
    print("long history", result, flush=True)
    assert 990000 < result["prefix_tokens"] < 1000000
    answer, usage = chat(history + [{"role": "user", "content": "Say green."}], scope)
    assert "green" in answer.lower()
    assert usage["prompt_tokens_details"]["cached_tokens"] > 990000
    assert (
        client.delete("/scopes/" + scope, headers=headers(scope, ident())).status_code
        == 204
    )


# Synthetic template check only. Never post real desktop data to /tokenize.
def tokens(messages, generate):
    result = client.post(
        "/tokenize",
        json=dict(
            model=MODEL,
            messages=messages,
            reasoning_effort="none",
            add_generation_prompt=generate,
        ),
    )
    result.raise_for_status()
    return result.json()["tokens"]


def alignment():
    history = [{"role": "system", "content": "只回答矩形颜色。"}]
    for color in ["red", "blue"]:
        image = {
            "type": "image_url",
            "uuid": ident(),
            "image_url": {
                "url": "data:image/jpeg;base64,"
                + base64.b64encode(picture(color)).decode()
            },
        }
        short = history + [{"role": "user", "content": [image]}]
        full = history + [
            {
                "role": "user",
                "content": [image, {"type": "text", "text": "这次是什么颜色？"}],
            }
        ]
        raw = tokens(short, False)
        # Pinned Qwen4 config.json: vision_end_token_id.
        end = max(i for i, token in enumerate(raw) if token == 248054) + 1
        actual = tokens(full, True)
        assert raw[:end] == actual[:end]
        old = tokens(history, False)
        assert old == actual[: len(old)]
        print("aligned history and image prefixes", len(old), end)
        history = full + [{"role": "assistant", "content": color}]


def check_replacement(prompt, usage):
    # Only the text before the changed image can be shared. Count the actual
    # Qwen4 placeholder offset, independent of cache block and template sizes.
    ids = tokens(prompt, True)
    assert usage["prompt_tokens_details"]["cached_tokens"] <= ids.index(248056)


def prefix(scope):
    """Replay equal-length inputs on both servers. The first pair is warmup."""
    for i in range(9):
        for size, count in (("short", 21), ("long", 1621)):
            history = [
                {
                    "role": "system",
                    "content": f"Sample {i} {size}. Only name the rectangle color in English."
                    + " example" * count,
                }
            ]
            color, other = ("blue", "red") if i % 2 else ("red", "blue")
            fid = ident()
            result = observe(
                scope,
                dict(
                    model=MODEL,
                    prefill="image_end",
                    frame_id=fid,
                    messages=history,
                    reasoning_effort="none",
                ),
                picture(color),
            )
            content = [
                {"type": "image_url", "image_url": None, "uuid": fid},
                {"type": "text", "text": "What color?"},
            ]
            prompt = history + [{"role": "user", "content": content}]
            times = []
            answer, usage = chat(prompt, scope, times=times)
            assert color in answer.lower()
            hit = usage["prompt_tokens_details"]["cached_tokens"]
            assert hit <= result["prefix_tokens"] <= usage["prompt_tokens"]
            content[0] = {
                "type": "image_url",
                "uuid": ident(),
                "image_url": {
                    "url": "data:image/jpeg;base64,"
                    + base64.b64encode(picture(other)).decode()
                },
            }
            answer, changed = chat(prompt, scope)
            assert other in answer.lower()
            check_replacement(prompt, changed)
            if i:
                row = dict(
                    sample=i,
                    size=size,
                    prefix_tokens=result["prefix_tokens"],
                    prompt_tokens=usage["prompt_tokens"],
                    cached_tokens=hit,
                    replacement_cached=changed["prompt_tokens_details"][
                        "cached_tokens"
                    ],
                    observe_ms=result["elapsed_ms"],
                    first_text_ms=times[0],
                )
                print("prefix", json.dumps(row), flush=True)
    assert (
        client.delete("/scopes/" + scope, headers=headers(scope, ident())).status_code
        == 204
    )


def changing_screen(scope):
    """4 consecutive candidate frames, only the last is used for generation."""
    for i in range(4):
        for split in (False, True) if i % 2 == 0 else (True, False):
            history = [
                {
                    "role": "system",
                    "content": f"Trial {i} variant {int(split)}. Only name the rectangle color in English."
                    + " example" * 1621,
                }
            ]
            meta = dict(model=MODEL, messages=history, reasoning_effort="none")
            prep = 0
            if split:
                prep = observe(scope, dict(meta, prefill="history_end"))["elapsed_ms"]
            hits = []
            for color in ("red", "blue", "yellow", "green"):
                fid = ident()
                result = observe(
                    scope, dict(meta, prefill="image_end", frame_id=fid), picture(color)
                )
                hits.append(result["cached_tokens"])
                prep += result["elapsed_ms"]
            content = [
                {"type": "image_url", "image_url": None, "uuid": fid},
                {"type": "text", "text": "What color?"},
            ]
            times = []
            answer, usage = chat(
                history + [{"role": "user", "content": content}], scope, times=times
            )
            assert "green" in answer.lower()
            if i:
                print(
                    "changing",
                    json.dumps(
                        dict(
                            sample=i,
                            history_first=split,
                            observe_hits=hits,
                            observe_ms=round(prep, 2),
                            first_text_ms=times[0],
                            cached_tokens=usage["prompt_tokens_details"][
                                "cached_tokens"
                            ],
                        )
                    ),
                    flush=True,
                )
    assert (
        client.delete("/scopes/" + scope, headers=headers(scope, ident())).status_code
        == 204
    )


def compare(scope):
    modes = ["native", "none", "image_end"]
    samples = {mode: [] for mode in modes}
    for mode in modes:
        group(scope, mode, "blue")
    for i in range(6):
        rotated = modes[i % 3 :] + modes[: i % 3]
        for mode in rotated:
            group(scope, mode, "red" if i % 2 else "blue", times=samples[mode])
    for mode, rows in samples.items():
        first, prep, cached = zip(*rows)
        print(
            "summary",
            mode,
            dict(
                median_first_ms=median(first),
                median_prepare_ms=median(prep),
                min_first_ms=min(first),
                max_first_ms=max(first),
                cached_tokens=cached,
            ),
        )
    assert (
        client.delete("/scopes/" + scope, headers=headers(scope, ident())).status_code
        == 204
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode",
        choices=[
            "native",
            "none",
            "image_end",
            "all",
            "window",
            "compare",
            "align",
            "prefix",
            "changing",
        ],
    )
    args = parser.parse_args()
    session, scope = ident(), ident()
    with httpx.Client(
        base_url="http://127.0.0.1:" + os.getenv("PORT", "18843"),
        headers={"Authorization": "Bearer " + os.environ["VLLM_API_KEY"]},
        timeout=900 if args.mode == "window" else 120,
        trust_env=False,
    ) as client:
        assert client.get("/health").is_success
        deployed = client.get("/v1/models").json()["data"][0]
        assert deployed["id"] == MODEL
        print(
            "served model",
            deployed["id"],
            "max_model_len",
            deployed.get("max_model_len"),
        )
        if args.mode == "changing":
            changing_screen(scope)
            raise SystemExit(0)
        if args.mode == "prefix":
            prefix(scope)
            raise SystemExit(0)
        if args.mode == "align":
            alignment()
            raise SystemExit(0)
        if args.mode == "compare":
            compare(scope)
            raise SystemExit(0)
        if args.mode == "window":
            assert deployed["max_model_len"] >= 1000000
            window(scope)
            raise SystemExit(0)
        for mode in (
            ["native", "none", "image_end"] if args.mode == "all" else [args.mode]
        ):
            group(scope, mode, "blue")
        if args.mode == "all":
            controls(scope)
            interrupt(scope)
