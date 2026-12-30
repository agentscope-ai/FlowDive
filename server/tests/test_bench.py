from types import SimpleNamespace

import pytest

from bench.analyze import measure
from bench.fd_timing import SegmentTrial


def test_same_host_phases():
    row = dict(
        start=0,
        built=1000,
        first=17000,
        finish=18000,
        blocks=1,
        tokens=2186,
        cached=2112,
        trial=2,
    )
    spans = [
        (1, 2, "launch"),
        (1, 3, "body"),
        (1, 4, "json"),
        (5, 7, "render"),
        (5, 6, "encode_chat_segments"),
        (7, 8, "full"),
        (7, 9, "submit"),
        (10, 12, "core_input"),
        (10, 11, "hash"),
        (12, 13, "lookup"),
        (14, 15, "launch"),
        (14, 15, "device"),
        (7, 16, "first_output"),
    ]
    spans = [
        (s * 1000, e * 1000, name, 2 if name == "device" else -1)
        for s, e, name in spans
    ]
    record = measure(row, spans, True)
    assert record["first_ms"] == 0.017
    assert record["device_ms"] == 0.002
    assert record["schedule_ms"] == 0.002
    assert record["execute_ms"] == 0.002
    with pytest.raises(ValueError, match="exactly one"):
        measure(row, spans + [spans[1]], True)
    with pytest.raises(ValueError, match="token budget"):
        measure(dict(row, cached=2048), spans, True)
    with pytest.raises(ValueError, match="mode"):
        measure(dict(row, trial=3), spans, True)


async def test_verify_inputs_and_alternate(monkeypatch):
    marks = []
    monkeypatch.setattr("bench.fd_timing.mark", lambda tag, *args: marks.append(tag))

    class Tokenizer:
        def tokenize_segment(self, text, *, allow_special):
            return [len(text), int(allow_special)]

    tokenizer = Tokenizer()
    trial = SegmentTrial()
    text = " example" * 200

    async def render(request):
        return [], [
            dict(
                prompt_token_ids=tokenizer.tokenize_segment(text, allow_special=False),
                mm_hashes={"image": [request.image]},
                mm_placeholders={"image": [(100, 920)]},
            )
        ]

    chat = SimpleNamespace(render_chat_request=render)
    trial.install(chat, tokenizer)
    req = SimpleNamespace(add_generation_prompt=True, image="a")
    for _ in range(6):
        await chat.render_chat_request(req)
    assert marks == ["full", "hit", "verified", "full", "hit", "hit", "full"]
    req.add_generation_prompt = False
    await chat.render_chat_request(req)
    assert trial.saved is None
    req.add_generation_prompt = True
    await chat.render_chat_request(req)
    req.image = "b"
    with pytest.raises(ValueError, match="Mismatched"):
        await chat.render_chat_request(req)
    assert tokenizer.tokenize_segment(text, allow_special=True)[1] == 1
    assert (
        tokenizer.tokenize_segment(text + "!", allow_special=False)[0] == len(text) + 1
    )


def test_engine_input_guard():
    from bench.fd_controls import Controls

    control = Controls(lambda *args: None)
    image = SimpleNamespace(
        identifier="a", mm_position=SimpleNamespace(offset=1, length=2)
    )
    request = SimpleNamespace(
        prompt_token_ids=[1, 2, 3],
        mm_features=[image],
        sampling_params=SimpleNamespace(
            temperature=0, sampling_type=SimpleNamespace(name="GREEDY"), max_tokens=32
        ),
    )
    control.begin()
    control.verify(request)
    control.begin()
    control.verify(request)
    request.prompt_token_ids[0] = 2
    with pytest.raises(ValueError, match="changed"):
        control.verify(request)
    request.prompt_token_ids[0] = 1
    image.mm_position.offset = 0
    with pytest.raises(ValueError, match="changed"):
        control.verify(request)
    request.sampling_params.temperature = 1
    with pytest.raises(ValueError, match="greedy"):
        control.verify(request)


def test_control_schedule_and_invalidation():
    from bench.fd_controls import Controls

    control = Controls(lambda *args: None)
    owner = object()

    def original(tokenizer, text, *, allow_special):
        return [len(text), int(allow_special)]

    hits = []
    for _ in range(37):
        control.begin()
        result = control.encode(original, owner, "short", False)
        assert result == [5, 0]
        result.append(99)
        assert control.encode(original, owner, "other", True) == [5, 1]
        hits.append(control.hits)
    assert hits == [0] * 13 + [0, 2, 2, 0] * 6
    control.begin()
    control.begin()
    assert control.reuse
    control.encode(original, owner, "short", True)
    control.encode(original, object(), "other", True)
    assert control.hits == 0
    control.reset()
    assert not control.segments and control.reference is None
