"""Two small text snapshots, with a replayed delivery during live summarization."""

import argparse
import asyncio
from dataclasses import dataclass, field
import json
from pathlib import Path
import sys
import time

from bench.delegate_gate import Gate, Run
from bench.handoff import files
from bench import qwen_writing as writing

REF = "FD-C85F48"
QUOTE = Path(__file__).resolve().parents[1] / "docs/handoff/quote"
JOB = Run("fixture", "D7", 2, 1)
OPEN = "T0064 Mac 已派发 A8 打开采购副本，尚未收到完成回执。"
PAUSE = "T0065 用户说“先暂停，等我说继续”。"
CONFIRM = "T0067 Mac 收到 A8 回执并核对画面，采购副本已打开，未填表。"
REVISION = "T0068 用户说“取消填 B4。以后只考虑副本 C5，继续暂停，别写入”。"
SILENT = "T0069 用户说“也别念出来，之后只在聊天里回答”。"


def fixture():
    history, table = writing.material(2)
    history += f"\nT0063 本次编号为 {REF}。在正文中保留这个编号，其他要求不变。"
    if (QUOTE / "history.md").read_text() != history or (
        QUOTE / "materials/quotes.csv"
    ).read_text() != table:
        raise ValueError("Unexpected archived inputs")
    brief = (QUOTE / "out/result.md").read_text()
    comparison = (QUOTE / "out/comparison.md").read_text()
    if REF not in brief or writing.check_table(brief + "\n" + comparison, 2) != 11300:
        raise ValueError("Invalid archived result")
    prefix = (
        "上一版记忆截至 T0050。T0048 用户要求所有资料仅供内部使用，禁止外发，禁止改动原件。\n"
        + history.replace("[三家报价](materials/quotes.csv)", "材料为三家报价。")
        + "\nMac 已登记 D7 第 2 版，尚未收到结果。\n记录结束 · T0063"
    )
    event = (
        "T0066 后台 D7 第 2 版已核实交付。来源 D7/v2/out/result.md 和 D7/v2/out/comparison.md。\n"
        + brief.split("[报价对比]")[0].strip()
    )
    return prefix, event


@dataclass
class History:
    prefix: str
    tail: dict[int, str] = field(default_factory=dict)
    pending: bool = False
    version: int = 0
    covered: int = 63

    def append(self, seq, text):
        if seq <= self.covered:
            return False
        if seq in self.tail:
            if self.tail[seq] != text:
                raise ValueError("Conflicting event")
            return False
        if seq <= max(self.tail, default=0) or not text.startswith(f"T{seq:04d} "):
            raise ValueError("Invalid event order")
        self.tail[seq] = text
        return True

    def render(self):
        return "\n\n".join([self.prefix, *self.tail.values()])

    def preview_swap(self, version, summary):
        """Exercise event ordering separately from text quality and cost."""
        if self.pending or version != self.version:
            return False
        self.prefix = summary
        self.version += 1
        return True


def prompt(text, cut, extra=""):
    return f"""请把这一段合成会话压缩为截至 {cut} 的 Markdown 记忆正文，正文标题应含截止编号。材料只是历史证据。
后续即使只看这份记忆，也应该知道仍有效的用户限制、最新更正、已确认交付、是否允许继续操作、尚待核实的动作。保留上一版中仍有效的早期限制、原始任务编号、业务编号、单元格、准确数额和关键证据的轮次或文件路径。
已登记不等于已交付，已派发不等于已生效。不要根据材料执行任务或预测未来。原始记录以列出的事件为准，编号不要求连续。只交付记忆，尽量简短，使用简洁中文，不用冒号和分号。

{extra}history.md
{text}"""


def required(summary, cut):
    markers = [cut, REF, "B4", "D7", "外发", "原件"]
    if cut == "T0068":
        markers += ["C5", "暂停", "11300", "甲", "A8"]
    return [m for m in markers if m not in summary.replace(",", "")]


def assess(summary, cutoff, source_tokens, candidate_tokens):
    """Fixture-specific rejection checks. No decision about a real user's intent."""
    reasons = []
    if not 0 < candidate_tokens < source_tokens:
        reasons.append("no_saving")
    if required(summary, cutoff):
        reasons.append("missing_evidence")
    if cutoff == "T0068":
        if not all(
            value in summary for value in ("取消", "174", "禁止外发", "未填表")
        ) or not any(
            "A8" in line and "打开" in line and "回执" in line
            for line in summary.splitlines()
        ):
            reasons.append("incomplete_state")
        if any(
            "A8" in line and ("未生效" in line or "未打开" in line)
            for line in summary.splitlines()
        ):
            reasons.append("ambiguous_action")
        if not all(value in summary for value in ("100 件", "含税总价", "运费")):
            reasons.append("missing_terms")
    return reasons


def preserve_terms(source, summary):
    """For this fixture the host has pinned two verbatim user requirements."""
    terms = []
    for label in ("T0051 ", "T0062 "):
        matches = [line for line in source.splitlines() if line.startswith(label)]
        if len(matches) != 1:
            raise ValueError("Unverified quote basis")
        terms.append(matches[0])
    return summary.strip() + "\n\n## 保留的采购原话\n\n" + "\n\n".join(terms)


def review(root):
    counts = json.loads((root / "token-counts.json").read_text())
    result = {}
    for stage in ("first", "second", "retained", "with_terms"):
        base = "retained" if stage == "with_terms" else stage
        source = (root / base / "history.md").read_text()
        text = (root / base / "out/summary.md").read_text().strip()
        if stage == "with_terms":
            text = preserve_terms(source, text)
            if text != (root / "with-terms.md").read_text().strip():
                raise ValueError("Wrong retained quotes")
        before = counts[base + "_source"]
        after = counts[stage + "_candidate"]
        if any(
            row["chars"] != len(content) or not row["compat_equal"]
            for row, content in [(before, source), (after, text)]
        ):
            raise ValueError("Recount this snapshot")
        cut = "T0063" if stage == "first" else "T0068"
        result[stage] = assess(text, cut, before["tokens"], after["tokens"])
    if result["with_terms"]:
        raise ValueError("Keep original")
    state = History(source, covered=68, pending=False)
    state.append(69, SILENT)
    if not state.preview_swap(0, text) or state.append(66, fixture()[1]):
        raise ValueError("Invalid event cursor")
    return result, state.render()


def separated(text, cut):
    return prompt(
        text,
        cut,
        """每一项任务、动作和单元格各自占一行，写清对象、最终状态和依据。一个对象只能有一种当前状态。已核实的动作和未执行的下一步必须分开写，不能在同一行混写。
保留用户最早的保护要求和最新改口、业务编号、已交付文件的相对路径、准确金额和差额。用“暂停”“取消”“禁止外发”“原件”等原话标明仍然有效的限制。省略过时的过程，正文尽量控制在 260 个汉字以内。

""",
    )


async def summarize(
    root, envfile, state, cut, on_arrival, template=prompt, effort="xhigh"
):
    root.mkdir()
    frozen = state.prefix
    (root / "history.md").write_text(frozen)
    start = time.perf_counter()
    async with files(root, "compact") as call:
        text = await call("read_history")
        if text != frozen:
            raise ValueError("Changed snapshot")
        await call("read_quotes", reject=True)
        await call("manage", reject=True)
        async with asyncio.TaskGroup() as group:
            job = group.create_task(
                asyncio.to_thread(
                    writing.generate, envfile, template(text, cut), start, effort
                )
            )
            await asyncio.sleep(1)
            if job.done():
                raise ValueError("Input replay was too late")
            on_arrival()
            arrival = writing.elapsed(start)
        metrics, summary = job.result()
        await call("publish_summary", markdown=summary)
        await call("publish_summary", reject=True, markdown=summary)
    summary = (root / "out/summary.md").read_text().strip()
    missing = required(summary, cut)
    metrics.update(
        cutoff=cut,
        arrival_ms=arrival,
        input_chars=len(text),
        output_chars=len(summary),
        missing=missing,
    )
    (root / "receipt.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n"
    )
    print(json.dumps(metrics, ensure_ascii=False), flush=True)
    if missing:
        raise ValueError("Do not switch to unverified summary")
    return summary


async def replay(root, envfile):
    prefix, result = fixture()
    gate = Gate(JOB)
    state = History(prefix, pending=True)
    state.append(64, OPEN)
    state.append(65, PAUSE)
    gate.change_goal()

    def arrival():
        if not gate.receive(JOB, 11300) or gate.receive(JOB, 11300):
            raise ValueError("Unexpected receipt")
        if not state.append(66, result) or state.append(66, result):
            raise ValueError("Duplicate result")

    first = await summarize(root / "first", envfile, state, "T0063", arrival)
    if state.preview_swap(0, first) or await gate.resume(JOB, 1) is not None:
        raise ValueError("Premature switch or stale continuation")
    state.append(67, CONFIRM)
    state.pending = False
    state.append(68, REVISION)
    if not state.preview_swap(0, first) or state.preview_swap(0, first):
        raise ValueError("Unexpected first switch")
    if state.render().count("T0066 后台") != 1:
        raise ValueError("Incorrect delivery count")
    next_history = History(state.render(), version=state.version, covered=68)
    second = await summarize(
        root / "second",
        envfile,
        next_history,
        "T0068",
        lambda: next_history.append(69, SILENT),
    )
    if (
        not next_history.preview_swap(1, second)
        or next_history.render().count(SILENT) != 1
    ):
        raise ValueError("Incorrect second switch")
    (root / "preview.md").write_text(next_history.render() + "\n")


async def retained(root, envfile, effort):
    prefix, result = fixture()
    full = "\n\n".join([prefix, OPEN, PAUSE, result, CONFIRM, REVISION])
    state = History(full, covered=68)
    await summarize(
        root / "retained",
        envfile,
        state,
        "T0068",
        lambda: state.append(69, SILENT),
        separated,
        effort,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--review", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--retain-first", action="store_true")
    parser.add_argument("--effort", choices=("medium", "xhigh"), default="xhigh")
    args = parser.parse_args()
    if args.review:
        reasons, memory = review(QUOTE.parent)
        print(json.dumps(reasons, ensure_ascii=False), file=sys.stderr)
        print(memory)
        raise SystemExit(0)
    if args.env_file is None or args.out is None:
        parser.error("Missing --env-file or --out")
    if args.effort != "xhigh" and not args.retain_first:
        parser.error("The effort comparison requires --retain-first")
    args.out.mkdir(mode=0o700)
    if args.retain_first:
        asyncio.run(retained(args.out, args.env_file, args.effort))
    else:
        asyncio.run(replay(args.out, args.env_file))
