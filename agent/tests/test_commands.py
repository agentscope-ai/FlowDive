import re
from pathlib import Path
from typing import get_args

import pytest

from flowdive.components.foreground import parse_command
from flowdive.components.foreground.commands import CommandError
from flowdive.schema import Action


def test_documented_actions_cover_the_protocol():
    guide = (Path(__file__).parents[2] / "docs/commands.md").read_text(encoding="utf-8")
    table = next(block for block in guide.split("\n\n") if "| `open:" in block)
    commands = [
        command for row in table.splitlines() for command in re.findall(r"`([^`]+)`", row.split("|")[1])
    ]
    verbs = {parse_command(command, 1280, 736).verb for command in commands}
    assert verbs == set(get_args(Action.model_fields["verb"].annotation))


@pytest.mark.parametrize(
    "line,expected",
    [
        ("show:0,0", {"x": 0, "y": 0}),
        ("hover:79,39", {"x": 79, "y": 39}),
        ("click:7,21", {"x": 7, "y": 21, "button": "left"}),
        ("click:7,21,right", {"x": 7, "y": 21, "button": "right"}),
        ("click:7,21,double", {"x": 7, "y": 21, "button": "double"}),
        ("drag:3,2->9,8", {"x": 3, "y": 2, "x2": 9, "y2": 8}),
        ("scroll:3,5,down", {"x": 3, "y": 5, "direction": "down"}),
        ("open:文本编辑", {"text": "文本编辑"}),
        ("open:~/My notes/a.txt", {"text": "~/My notes/a.txt"}),
        ("open:https://example.org/a?b=c", {"text": "https://example.org/a?b=c"}),
        ("key:cmd+shift+n", {"text": "cmd+shift+n"}),
        ("key:return", {"text": "return"}),
        (r'type:"  开始\n\"click:1,1\" "', {"text": '  开始\n"click:1,1" '}),
        ('type:"👩‍💻"', {"text": "👩‍💻"}),
        ("say:click:3,5", {"text": "click:3,5"}),
        ("ask:哪一个？", {"text": "哪一个？"}),
        ("delegate:取消讲稿", {"text": "取消讲稿"}),
        ("wait:D7", {"text": "D7"}),
        ("wait", {}),
        ("hold", {}),
        ("stop", {}),
        ("done", {}),
    ],
)
def test_action_payload(line, expected):
    action = parse_command(line + "\n", 80, 40)
    assert action.model_dump(exclude_none=True) == {"verb": line.partition(":")[0], **expected}


@pytest.mark.parametrize(
    "spaced,canonical",
    [
        ("click: 7,21", "click:7,21"),
        ("click:7, 21 ", "click:7,21"),
        ("  click : 7 , 21 , right ", "click:7,21,right"),
        ("show: 1,3", "show:1,3"),
        ("drag: 0, 1 -> 7, 8", "drag:0,1->7,8"),
        ("scroll: 3, 5, down", "scroll:3,5,down"),
        ("key: cmd + shift + n", "key:cmd+shift+n"),
        (" wait: D7 ", "wait:D7"),
        (" hold ", "hold"),
        ('type: "  a , b -> c + d  " ', 'type:"  a , b -> c + d  "'),
    ],
)
def test_only_layout_spaces_are_ignored(spaced, canonical):
    assert parse_command(spaced + "\r\n", 80, 40) == parse_command(canonical, 80, 40)


@pytest.mark.parametrize("verb", ["say", "ask", "delegate", "open"])
def test_text_arguments_stay_verbatim(verb):
    text = "A  B , C + D -> E"
    assert parse_command(f"{verb}:{text}", 80, 40).text == text


@pytest.mark.parametrize(
    "line,reason",
    [
        ("   ", "invalid_line"),
        ("pause", "missing_separator"),
        ("click: ", "missing_argument"),
        ("say: hello", "invalid_spacing"),
        ("click:1 2,3", "invalid_pointer"),
        ("click:80,39", "out_of_bounds"),
        ("key:volumeup", "unsupported_key"),
        ('type:"unclosed', "invalid_text"),
        ("open:https://example.org:abc", "invalid_target"),
        ("wait:D0", "invalid_task"),
        ("play:music", "unsupported_command"),
    ],
)
def test_format_errors_have_specific_reasons(line, reason):
    with pytest.raises(CommandError) as exc:
        parse_command(line, 80, 40)
    assert exc.value.reason == reason


@pytest.mark.parametrize(
    "line",
    [
        "click:1,2 3",
        "click:1, 2\n done",
        "click:1,2\n ",
        "click:1,\t2",
        "cli ck:7,21",
        "drag:1,2 - > 3,4",
        "key:cmd+s pace",
        "click:79,40",
        "show:-1,3",
        "drag:1,2->1,40",
        "hover:１,3",
        "click:1,2,left",
        "click:1,2,other",
        "click:1,2\nkey:return",
        "scroll:1,1,right",
        "key:cmd+cmd+a",
        "key:cmd+unknown",
        "key:shift",
        "key:cmd++a",
        "key:F2",
        "wait:7",
        "hold:",
        "stop:now",
        "done\n\n",
        "open:../tmp",
        "open:javascript:alert()",
        "open:https://",
        "done\v",
        "wait:D12345678901",
        "open:file:///etc/hosts",
        "open:https://foo@bar.org",
        'type:"abc"key:return',
        'type:""',
        r'type:"\u0000"',
        'type:["x"]',
        r'type:"\ud834"',
        'type:"a\nb"',
        "say:ok\nstop",
        "ask:",
        "delegate: ",
        "manage:D7",
        "kill:D7",
        "shell:pwd",
        "hotkey:cmd+s",
        "",
    ],
)
def test_invalid_action_rejected_as_a_whole(line):
    with pytest.raises(ValueError):
        parse_command(line, 80, 40)


@pytest.mark.parametrize(
    "deltas,expected",
    [
        (
            ["s", "ay", ":", "首句", "。还有", "一句！", "尾巴"],
            [("say", "首句。"), ("say", "首句。还有一句！")],
        ),
        (["ask:Really", "?"], [("ask", "Really?")]),
        (["say:3.", "14 units.", " Another"], [("say", "3.14 units.")]),
        (["type:", '"第一句。"'], []),
        (["delegate:写作。"], []),
        (["say: 前置空格。"], []),
        (["say:hi\nclick:1,2。"], []),
        (["click:1,2", "\nsay:你好！"], []),
        (["ask:无标点"], []),
    ],
)
def test_speech_never_turns_partial_actions_into_commands(deltas, expected):
    from flowdive.components.foreground.commands import SpeechPreview

    preview = SpeechPreview()
    assert [part for delta in deltas if (part := preview.feed(delta))] == expected
