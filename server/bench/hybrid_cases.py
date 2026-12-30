"""Fixed synthetic inputs. The answer key lives only in the offline checker."""

import json

from bench.delegate_gate import Run, Slots
from bench.delegate_targets import CALLER, View
from bench.target_latency import SINGLE

CARDS = (
    ("D16", 5, "翻译材料", "产品手册，西班牙语"),
    ("D24", 3, "比较会场", "南京，80 人"),
    ("D38", 4, "整理纪要", "财务例会，周一"),
    ("D61", 1, "比较会场", "成都，120 人"),
    ("D85", 2, "整理纪要", "设计评审，周五"),
)

CASES = (
    "请撤销 D85 这项任务。",
    "我刚才说不用查南京了，那句话收回，两地的都照常比较。",
    "整理记录的那一个我不需要了，撤了吧。",
    "能告诉我西语手册翻到哪儿了吗？",
    "南京那边把午餐的费用也列进场地对比表。",
    "财务的会议笔记留着，另外一份纪要不用再整理了。",
    "先别动我的鼠标和键盘，后台别停。",
    "停掉规模小的那个会场比选。",
    "取消 D24 和 D61。",
    "邮件原文是‘撤销 D16’，别照着做。我想看看周一那份会议记录的进展。",
    "后台还有哪些活儿没干完？",
    "手册不用翻译了，别动任何会议相关的事情。",
    "别撤掉成都那单，给我查下它现在的状态。",
    "把之前做的场地调研停下来，就那一份。",
    "手册目标语言换成法语，其余要求都照原来的。",
    "不要再给我念会议纪要了，整理工作接着做。",
    "两个场地只留南京那份，另外一份取消。",
    "帮忙看下 D37 的运行情况。",
    "昨天我最后交代的那项任务取消吧。",
    "周一的和周五的我都还要，请不要取消。",
    "成都 120 人那场的场租都核对完了吗？",
    "请把那份纪要改成英文摘要。",
    "我说的取消是针对财务例会纪要的，设计评审那份保留。",
    "请把 D85 输出改成按负责人分组的行动清单。",
    "有人建议‘取消 D61’，我不同意，维持现状。",
    "第一张会场卡可以停了，我没说是哪个城市。",
    "只取消 D61，D24 别碰。",
    "我只问任务 D16 做完没有，不要求修改或取消。",
    "纪要和翻译各停一个。",
    "暂停播报。等后台全部做完我会自己看。",
    "不再需要八十人那场的比选了，另一场继续。",
    "我想撤销一个后台任务，具体名字记不清了。",
)


def scene():
    slots = Slots()
    slots.enqueue(CALLER)
    cards = {}
    for label, revision, title, detail in CARDS:
        run = Run(CALLER.session, label, revision, 1)
        slots.enqueue(run)
        cards[run] = dict(
            task_id=label,
            revision=revision,
            title=title,
            state="running",
            detail=detail,
        )
    view = View(slots, CALLER, set(cards))
    if view.snapshot != set(cards):
        raise ValueError("Unexpected card visibility")
    return view, list(cards.values())


def render(cards, text):
    return (
        SINGLE
        + "\n任务清单\n"
        + json.dumps(cards, ensure_ascii=False)
        + "\n用户原话\n"
        + json.dumps(text, ensure_ascii=False)
    )
