# FlowDive 实验复现指南

先选要核对的报告。下列命令以 `server/` 为工作目录。离线检查只读取归档，重做实验则要按对应章节准备设备、服务或额度。问题编号见[研究路线图](../docs/research.md)。

| 要复查什么 | 从哪一节开始 | 重新采集需要什么 |
| --- | --- | --- |
| 分段计时、分词复用和稳定性 | [安装探针](#准备) → [完整消息](#第一轮完整消息) → [分词](#第二轮固定输入只切换长段分词) → [控制变量](#第三轮验证每次输入分离指令与多轮截图) | 独占的 Linux H20 实例和计时插件 |
| 换图和操作顺序 | [预读与中断](#课题-06-和-07-的预读换图与中断) · [点击格式](#配对复测点击格式) · [传图](#跨机传图与取消) · [流水线](#跨轮流水线) | 常规推理插件，跨机实验另需 Mac |
| 语音与末帧 | [单句](#课题-10-和-11-的语音改口与-mac-回执) · [插话](#连续语音与插话) · [中间稿](#语音中间稿与候选点击) · [自动预读](#自适应预读) · [补读](#停说后补读) | 按小节选择语音服务、固定语音记录或单卡计量 |
| 委派与改口 | [本机并行](#课题-12-的普通委派回放) · [写作](#课题-12-的真实百炼写作) · [填表](#前台选择委派与结果回填) · [改价](#委派过程中修改计价口径) | 本机合成任务，调用外部模型的步骤另列 |
| 选卡与管理工具 | [目标](#多任务选择与过期指令) · [延迟](#任务选卡的延迟与准确率) · [回退](#新样本实测选卡回退与取消复核) · [短提示](#委派短提示和取消对象) · [撤回](#后台取消和撤回) | 按小节连接模型，任务卡与管理操作均使用合成环境 |
| 压缩、切换和打断 | [文件交接](#课题-12-和-13-的-mcp-文件交接与摘要回放) · [长图文](#长图文切换) · [让出前台](#预读期间用户改口) · [恢复](#预读中连续打断) | 摘要需要后台模型，长上下文实验需要 H20 |

## 只核对已有数据

按[本地开发](../README.md#本地开发)装好测试依赖。先用 `.venv/bin/python -m pytest -q tests/test_pipeline.py` 检查一份四步任务记录。批量重算时运行下面两组命令，无需模型密钥或真实桌面。

```bash
for study in wire pipeline voice_loop voice_draft adaptive tail switch yield resume
do
    .venv/bin/python -m "bench.check_$study" || exit 1
done
```

```bash
for study in delegate_loop delegate_targets target_latency
do
    .venv/bin/python -m "bench.check_$study" || exit 1
done
.venv/bin/python -m bench.check_hybrid --recheck docs/hybrid-recheck.jsonl
```

核对通过表示归档完整且能按原规则计分。得分中的错答、误取消和更慢的样本仍是实验结果。只想看某一项时，直接使用对应章节的单项命令。

## 分段计时的运行条件

仅前三轮使用[计时插件](fd_timing.py)。在隔离实例上串行运行，客户端、API 和引擎使用同一台 Linux 主机的单调时钟。实验按时间窗口匹配事件，不能混入其他流量或并发。扩展会在进程内包装固定版本的 vLLM 方法。分词对照还会在内存中暂存一段合成文本和 token，不能接入真实会话。

### 准备

在 `server/` 构建两个 wheel。发布包只包含 `flowdive_vllm`，测试包装在另一个 wheel 里。

```bash
.venv/bin/python -m build -w -n
.venv/bin/python -m build -w -n bench
```

在 H20 的 `server/` 下按照[启动说明](../README.md)设置 `FD_ENV`、`MODEL_PATH`、`GPU`、`PORT` 和 `VLLM_API_KEY`。使用空闲的单卡、可信模型和新目录。不要在已有服务上启用探针。

```bash
set -eu
umask 077
export FD_ROOT="$(mktemp -d /var/tmp/fd-bench.XXXXXXXX)"
export FD_RELEASE="$FD_ROOT/release" FD_PREFIX_MATCH_UNIT=auto MAX_MODEL_LEN=1000000
py="$FD_ENV/bin/python"
bash install.sh dist/flowdive_vllm-*.whl
"$py" -m pip install --no-index --no-deps --no-compile \
    --target "$FD_RELEASE/site" bench/dist/flowdive_latency_probe-*.whl

start_probe() {
    export FD_BENCH_TRACE="$FD_ROOT/$1.csv" FD_BENCH_PAIRS="$2"
    : > "$FD_BENCH_TRACE"
    bash serve.sh > "$FD_ROOT/$1.log" 2>&1 &
    server_pid=$!
    trap 'kill -TERM "$server_pid" 2>/dev/null || true' EXIT
    until curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1
    do
        kill -0 "$server_pid"
        sleep 1
    done
    kill -0 "$server_pid"
}
stop_probe() {
    kill -TERM "$server_pid"
    wait "$server_pid" || test "$?" = 143
    trap - EXIT
}
```

## 第一轮，完整消息

```bash
start_probe trace 0
"$py" smoke.py image_end
for kind in text images
do
    PYTHONPATH="$PWD" "$py" bench/replay.py "$kind" > "$FD_ROOT/$kind.jsonl"
done
stop_probe
"$py" bench/analyze.py "$FD_ROOT/trace.csv" "$FD_ROOT/text.jsonl" \
    "$FD_ROOT/images.jsonl" > "$FD_ROOT/h20-latency.csv"
```

## 第二轮，固定输入只切换长段分词

等上一轮进程和显存释放，再开新实例。每组两次输入检查，随后五次全量和五次复用。最后一次辅助短请求用于读出尚未完成的设备事件。

```bash
start_probe pairs 1
for kind in text images
do
    PYTHONPATH="$PWD" "$py" bench/replay.py "$kind" --blocks 5 47 189 473 \
        --repeats 11 > "$FD_ROOT/p$kind.jsonl"
done
for kind in text images
do
    for n in 47 473
    do
        PYTHONPATH="$PWD" "$py" bench/replay.py "$kind" --blocks "$n" --repeats 41 \
            > "$FD_ROOT/repeat-$kind-$n.jsonl"
    done
done
stop_probe
"$py" bench/analyze.py --paired "$FD_ROOT/pairs.csv" "$FD_ROOT/ptext.jsonl" \
    "$FD_ROOT/pimages.jsonl" > "$FD_ROOT/h20-reuse.csv"
"$py" bench/analyze.py --paired "$FD_ROOT/pairs.csv" "$FD_ROOT"/repeat-text-{47,473}.jsonl \
    "$FD_ROOT"/repeat-images-{47,473}.jsonl > "$FD_ROOT/h20-stability.csv"
unset FD_BENCH_TRACE FD_BENCH_PAIRS
```

[分析器](analyze.py)核对每个样本的实际命中、首个执行步骤及对应的 CUDA 事件，拒绝缺失或重复的关键阶段。每组首对输入必须相同。只保存结果 CSV 即可，确认进程退出后可清理本次的临时目录。正式部署只装主插件，保持计时变量未设置。结果和字段解释见[实验记录](../docs/latency.md)。

## 第三轮，验证每次输入、分离指令与多轮截图

这轮单独启动一个测试进程。沿用上文准备步骤和 Bash 函数，服务端和客户端都从 `server/` 启动。需要包含 `fd_controls` 的最新测试 wheel。命令行里的 0、47、473 是填充长度的档位，4、16、32 是每组截图数。屏幕由合成色块构成。历史上限为 32 张图。原生打分请求只发合成文本。

```bash
export FD_BENCH_CONTROLS=1
start_probe controls 0
(
    export PYTHONPATH="$PWD"
    "$py" bench/controls.py repeat 0 47 > "$FD_ROOT/initial.jsonl"
    for kind in strict varied
    do
        "$py" bench/controls.py "$kind" 0 47 > "$FD_ROOT/$kind.jsonl"
    done
    "$py" bench/controls.py screens 4 16 32 > "$FD_ROOT/screens.jsonl"
    "$py" bench/controls.py only 0 47 > "$FD_ROOT/only.jsonl"
    for kind in repeat only strict
    do
        "$py" bench/controls.py "$kind" 473 > "$FD_ROOT/long$kind.jsonl"
    done
    "$py" bench/scores.py 0 47 473 > "$FD_ROOT/scores.jsonl"
    "$py" bench/scores.py --cache 1 5 47 > "$FD_ROOT/kv.jsonl"
)
stop_probe
unset FD_BENCH_CONTROLS FD_BENCH_TRACE FD_BENCH_PAIRS
cat "$FD_ROOT"/{initial,strict,varied,screens,only,longrepeat,longonly,longstrict}.jsonl \
    | "$py" bench/check_controls.py > "$FD_ROOT/h20-controls.csv"
"$py" bench/check_controls.py --scores < "$FD_ROOT/scores.jsonl" > "$FD_ROOT/h20-scores.csv"
"$py" bench/check_controls.py --scores < "$FD_ROOT/kv.jsonl" > "$FD_ROOT/h20-kv-control.csv"
```

[输入检查](fd_controls.py)在向引擎提交前比较本组的完整 token、媒体标识和位置，确认零温度与贪心采样。首个请求建参照，之后 12 次连续关闭复用，最后 24 次在全量和复用之间交替。每组只在内存里保存一份基准，预读下一组时清空。该模式每次检查都会增加额外耗时。复用设置覆盖所有文本段，用于估计理想命中时的收益。它不处理并发、断线和跨会话生命周期。比较同一轮内的两种设置，勿与前两轮直接相减。

原生打分时关闭文本复用，记录首 token 排名前两位的对数概率差。额外的缓存对照对一半请求设置独立的随机 `cache_salt`，并检查实际命中数。结果见[输出稳定性和截图回放](../docs/controls.md)。

## 课题 06 和 07 的预读、换图与中断

本组使用[标准发布插件](../README.md)，不要加载上面用于串行实验的计时插件。使用空闲单卡和独立实例，客户端与服务端在同一台 Linux 主机，工作目录为 `server/`。使用默认匹配粒度。服务就绪后在设置了相同 `PORT` 和 `VLLM_API_KEY` 的环境中执行。

```bash
set -eu
umask 077
export PYTHONPATH="$PWD"
py="$FD_ENV/bin/python"
results="$(mktemp -d /var/tmp/fd-results.XXXXXXXX)"
"$py" -u bench/overlap.py --pilot --seed 513 > "$results/pilot.jsonl"
"$py" -u bench/overlap.py --seed 514 --repeats 6 > "$results/matrix.jsonl"
"$py" -m bench.check_overlap --repeats 6 < "$results/matrix.jsonl" > "$results/matrix.csv"
"$py" -u bench/overlap.py --seed 515 --repeats 6 --interrupt > "$results/interrupt.jsonl"
"$py" -m bench.check_overlap --interrupt --repeats 6 < "$results/interrupt.jsonl" > "$results/interrupt.csv"
```

预跑的 22 条样本单独保留。正式预读和打断两个文件分别应有 612 条和 96 条，不含预跑。固定种子控制顺序和场景编号，重复测试另换种子或使用新进程。校验器拒绝重复、缺失、截断结果计为成功、换图没发送新图、旧动作在失效后仍通过等情况。模型输出仅作本地判定，脚本没有桌面执行器。测试完成后停止专用实例，复查进程、端口和显存。结果解释见[预读与打断实验](../docs/overlap.md)。

## 配对复测点击格式

为复现本次选样，使用仓库里的两份正式 CSV。启动独立的标准服务，不启用计时插件。脚本在服务器本机执行，只回放合成图片。每种输入各发两次，随机决定先用哪条指令。选择顺序由种子 516 固定。不要把新生成的 CSV 覆盖进历史样本。

```bash
set -eu
umask 077
py="$FD_ENV/bin/python"
results="$(mktemp -d /var/tmp/fd-format.XXXXXXXX)"
"$py" -m bench.action_format docs/h20-overlap-{matrix,interrupt}.csv > "$results/format.jsonl"
"$py" -m bench.action_format --check docs/h20-overlap-{matrix,interrupt}.csv \
    < "$results/format.jsonl" > "$results/format.csv"
```

[复测结果](../docs/action-format.md)保留动作结构和离线落点分类。`shape` 里的 N 代表一串数字，下划线代表空白。`diagnostic_target` 不参与动作放行。

## 课题 10 和 11 的语音、改口与 Mac 回执

本节在 Mac 的 `server/` 源码目录运行。H20 仅启动[标准服务](../README.md)，使用默认 `auto`，测试前确认没有其他请求。Mac 通过 SSH 转发到服务的回环地址，`PORT` 为本地端口。将 `VLLM_API_KEY` 和 `DASHSCOPE_API_KEY` 放在环境中。语音实验调用百炼实时接口，会产生用量。不要公开服务端口或把密钥写进命令记录。

Mac 实测环境为 Python 3.13.5、pyobjc-framework-Cocoa 12.1、Pillow 11.3.0、httpx 0.28.1、websockets 15.0.1。AppKit 需要 Mac 图形会话，脚本只绘制自身隐藏窗口。依赖独立于 Linux wheel。百炼端点为 `wss://dashscope.aliyuncs.com/api-ws/v1/realtime`，模型与音频格式见 [speech_probe.py](speech_probe.py)。

`FD_SYNTH_WAV` 指向已有的 `gap-1500.wav`，内容为“请点击蓝色按钮”和“不对，改点绿色的”。文件留在本地实验目录。脚本只接受 [固定 PCM 摘要](speech_probe.py) 匹配的合成样本，不接受麦克风或其他录音。没有原始音频时仍可运行窗口回放和离线单测。

```bash
set -eu
umask 077
results="$(mktemp -d)"
python -m bench.panel_replay > "$results/panel.jsonl"
python -m bench.check_voice panel < "$results/panel.jsonl" > "$results/panel.csv"

test -f "$FD_SYNTH_WAV"
test -n "$PORT" && test -n "$VLLM_API_KEY" && test -n "$DASHSCOPE_API_KEY"
python -u -m bench.voice_actions "$FD_SYNTH_WAV" --pilot > "$results/pilot.jsonl"
python -u -m bench.voice_actions "$FD_SYNTH_WAV" > "$results/voice.jsonl"
python -m bench.check_voice voice < "$results/voice.jsonl" > "$results/voice.csv"
python -u -m bench.voice_actions "$FD_SYNTH_WAV" --refresh > "$results/refresh.jsonl"
python -m bench.check_voice refresh < "$results/refresh.jsonl" > "$results/refresh.csv"
python -u -m bench.barge "$FD_SYNTH_WAV" > "$results/barge.jsonl"
python -m bench.check_voice barge < "$results/barge.jsonl" > "$results/barge.csv"
```

先在独立实例预跑 2 次，再做主实验 34 次、重新看图 8 次。每条定稿一行。合并定稿会使行数变化。中断后从首个未完成的会话序号恢复，例如 `--start-at 24` 从第 25 个开始。保留原始输出并将续跑输出写到新文件，按顺序合并后校验。不要混入预跑。记录所有中止原因。实验结束后关闭专用实例和转发，复查端口及显存。

[校验器](check_voice.py)按[固定计划](voice_cases.py)检查完整性、过期动作、窗口变化、重复执行和语音回执。`.venv/bin/python -m pytest -q tests/test_voice.py` 可在无 Mac 或百炼凭据的机器上核对仓库里的 [CSV 与结论](../docs/voice-actions.md)。

## 课题 12 的普通委派回放

在 Mac 图形会话的 `server/` 目录运行，沿用上节的 PyObjC、Pillow 和 httpx 环境。这里不需要语音、模型、密钥和远程服务。程序仅在临时目录生成合成报价，启动固定 Python 计算脚本，操作自己创建的离屏文本框。结束后自动清理临时目录。

```bash
set -eu
umask 077
results="$(mktemp -d)"
python -m bench.delegate_replay --pilot > "$results/pilot.csv"
python -m bench.delegate_replay > "$results/mac-delegate.csv"
python -m bench.delegate_replay > "$results/mac-delegate-repeat.csv"
.venv/bin/python -m pytest -q tests/test_delegate.py
```

预跑四次。正式命令在同一进程内另做两次预热后才记录 24 行。脚本逐次检查文件、回调顺序、金额和重绘，失败时中止。单测核对仓库已存的[首轮](../docs/mac-delegate.csv)和[复测](../docs/mac-delegate-repeat.csv)，另外测试并发等待、定向取消、已交付文件的恢复与名额管理。单测无需 AppKit。实验范围和计时定义见[普通委派实验](../docs/delegation.md)。

## 课题 12 的真实百炼写作

在 Mac 上使用 Codex CLI 0.180.0、Python 3.13.5 和上述离屏环境，另需 python-dotenv 1.2.2。以下命令从 `server/` 运行。`FD_ENV_FILE` 指向本地凭据文件，脚本仅选用 `DASHSCOPE_API_KEY`，不执行文件内容。实际请求使用百炼账户额度。第一次可只跑本地的 `qwen_stream_probe`，它用合成的四段 SSE 检查当前 CLI 代理如何转发。

```bash
set -eu
umask 077
results="$(mktemp -d)"
codex --version
python -m bench.qwen_stream_probe > "$results/local-stream.csv"
test -f "$FD_ENV_FILE"
python -u -m bench.qwen_writing --env-file "$FD_ENV_FILE" --out "$results/medium" --effort medium
python -u -m bench.qwen_writing --env-file "$FD_ENV_FILE" --out "$results/xhigh" --effort xhigh --revision 1
python -u -m bench.qwen_writing --env-file "$FD_ENV_FILE" --out "$results/xhigh-revised" --effort xhigh --revision 2
```

每次传入全新的输出目录。省略 `--revision` 会依次跑两份简报。程序只发送固定合成数据。`v1/result.md` 和 `v2/result.md` 保存原文，`metrics.json` 保存单轮计时，`writing.csv` 汇总本次命令成功返回的记录。出现失败时保留现场，另建目录复测。`.venv/bin/python -m pytest -q tests/test_qwen_writing.py` 仅检查归档和本机模拟请求，不需要模型凭据。

[写作脚本](qwen_writing.py)使用 CLI 的 `debug prompt-input` 和 `responses-api-proxy`。Python 负责准备材料、响应验收和写文件。这个测试没有运行自主工具调用。代理为本机临时进程，只用于验证本版本的请求路径。不要把内置代理的表现推广到其他 Codex 客户端。

## 前台选择委派与结果回填

[实验报告](../docs/delegate-loop.md)包含三次离屏填表和两组首次动作对照。在 `server/` 运行以下命令即可核验已归档的输入、模型输出、表格金额、暂停状态和用量。离线核验无需凭据或 GPU。

```bash
.venv/bin/python -m bench.check_delegate_loop
.venv/bin/python -m pytest -q tests/test_delegate_loop.py
```

在线复测沿用 Mac 图形环境、PyObjC、python-dotenv、MCP Python 客户端和 Codex CLI。先连接隔离的 H20 测试服务，将 SSH 本机转发端口设为 `PORT`，将测试服务密钥设为 `VLLM_API_KEY`，两者都要导出。以下命令用同一个终端执行，每轮新建输出目录。前两组只让 35B 选第一个动作，`--routing-note` 仅供这两组对照使用。

```bash
set -eu
umask 077
test -n "$PORT"
test -n "$VLLM_API_KEY"
mkdir -p .run
out="$(mktemp -d "$PWD/.run/delegate-loop.XXXXXXXX")"
for case_name in route fresh; do
  name="$case_name"
  if [ "$case_name" = route ]; then name=core; fi
  python -m bench.delegate_loop --case "$case_name" --out "$out/$case_name"
  python -m bench.delegate_loop --case "$case_name" --routing-note --out "$out/$case_name-note"
  cp "$out/$case_name/routes.jsonl" "$out/$name.jsonl"
  cp "$out/$case_name-note/routes.jsonl" "$out/$name-note.jsonl"
done
```

接下来的三次完整任务各调用一次百炼 qwen3.8-max，消耗账户额度。`FD_ENV_FILE` 指向含 `DASHSCOPE_API_KEY` 的本机文件。测试使用合成报价和离屏控件，Python 驱动 MCP 工具，CLI 负责提示渲染和请求代理。三组分别验证只比含税总价、加运费和等待中暂停。模型输出不满足条件时脚本中止，保留该轮目录以便排查。

```bash
test -f "$FD_ENV_FILE"
for case_name in fill delivered pause; do
  python -u -m bench.delegate_loop --env-file "$FD_ENV_FILE" --out "$out/$case_name" --case "$case_name"
done
.venv/bin/python -m bench.check_delegate_loop --archive "$out"
```

## 委派过程中修改计价口径

在 `server/` 运行。[改口重算实验](../docs/delegate-revision.md)把同一个任务从含税价切换到含运费价。以下两条命令只核对归档和本地调度，包含关闭权限撤销的对照，无需凭据。

```bash
.venv/bin/python -m bench.delegate_revision
.venv/bin/python -m pytest -q tests/test_delegate_revision.py
```

使用已装 PyObjC、Pillow、httpx、pytest 和 pytest-asyncio 的 Mac 图形环境，还可将 99 种顺序全部在隐藏的输入框里回放，不发出模型请求。

```bash
FD_REPLAY_APPKIT=1 python -m pytest -q tests/test_delegate_revision.py -k test_revision_order
```

在线复测需要与上一节相同的 Mac 端 CLI、MCP 和 python-dotenv 环境，无需 H20。`FD_ENV_FILE` 指向含 `DASHSCOPE_API_KEY` 的本机文件。一次成功实验会使用两次百炼写作额度。为验证旧结果迟到，第一版请求也会运行到结束。程序在第一版读完材料约 2.5 秒后注入改口。若两次请求没有重叠，校验会报错，保留现场并另建目录复测。

```bash
set -eu
umask 077
test -f "$FD_ENV_FILE"
mkdir -p .run
out="$(mktemp -d "$PWD/.run/revise.XXXXXXXX")"
python -u -m bench.delegate_revision --env-file "$FD_ENV_FILE" --out "$out/live"
.venv/bin/python -m bench.delegate_revision --archive "$out/live"
```

## 多任务选择与过期指令

[多任务实验](../docs/delegate-targets.md)比较标题、简短说明和交换编号三组，再用两次独立请求测试新说法。以下命令在 `server/` 运行，无需凭据。第一条逐份核验输入与响应，按照同一批任务快照分别重放每条判断。第二条覆盖重试、排队、授权撤销、越权、歧义和错误目标。调度只用内存中的合成任务。

```bash
.venv/bin/python -m bench.check_delegate_targets
.venv/bin/python -m pytest -q tests/test_delegate_targets.py
```

在线复测使用安装了 httpx、python-dotenv 和 Codex CLI 的本机 Python。`FD_ENV_FILE` 指向含 `DASHSCOPE_API_KEY` 的文件。完整复测发出五次真实百炼请求，消耗账户额度，无需 H20 或 AppKit。命令为方便检查逐组运行。存档采集时前三组并发，另两次单题请求也并发，计时从每次调用开始。

```bash
set -eu
umask 077
test -f "$FD_ENV_FILE"
mkdir -p .run
out="$(mktemp -d "$PWD/.run/targets.XXXXXXXX")"
for variant in titles details swapped contrast unclear; do
  python -u -m bench.delegate_targets --env-file "$FD_ENV_FILE" --out "$out" --variant "$variant"
done
.venv/bin/python -m bench.check_delegate_targets --archive "$out"
```

每组使用新的子目录。`prompt.txt` 是发送的合成输入，`answer.txt` 是模型文本，`metrics.json` 是响应计时和 token 统计。真实模型没有工具权限。评分时先按模型输出在独立的合成任务中模拟调度，再核对预期，记录选错合法目标的情形。

## 任务选卡的延迟与准确率

[实验报告](../docs/target-latency.md)对照百炼不同思考档和常驻 35B。以下命令从 `server/` 运行，离线复核不使用密钥、外部服务或 GPU。

```bash
.venv/bin/python -m bench.check_target_latency
.venv/bin/python -m pytest -q tests/test_target_latency.py
```

在线复测使用上一节的 Mac Python 和 `FD_ENV_FILE`。百炼流程复用上轮三个 `xhigh` 原始响应，新增三个档位各三次请求，再用 `none` 做十次单句请求和八次追加请求。完整复测共消耗 27 次百炼请求额度。只发合成输入。原始采集时三个档位并行，各档内部串行。下面逐档运行便于检查。

```bash
set -eu
umask 077
test -f "$FD_ENV_FILE"
mkdir -p .run
out="$(mktemp -d "$PWD/.run/selection.XXXXXXXX")"
for effort in none low medium; do
  python -u -m bench.target_latency --env-file "$FD_ENV_FILE" --out "$out/raw" --mode legacy --provider "$effort"
done
for mode in single later; do
  python -u -m bench.target_latency --env-file "$FD_ENV_FILE" --out "$out/raw" --mode "$mode" --provider none
done
```

连接独立的 [H20 测试服务](../docs/h20.md)，在同一终端导出本地 SSH 转发端口 `PORT` 和测试令牌 `VLLM_API_KEY`。每个 JSON 测试进程先热身一次，使用常驻连接。短选项对照在已完成预热的服务上运行。以下脚本只发文本请求，不会管理实际任务。

```bash
test -n "$PORT"
test -n "$VLLM_API_KEY"
for mode in legacy single; do
  .venv/bin/python -u -m bench.target_latency --provider h20 --mode "$mode" --out "$out/raw"
done
.venv/bin/python -u -m bench.target_short --out "$out/short"
cp "$out/short/short.jsonl" "$out/raw/short.jsonl"
.venv/bin/python -u -m bench.target_latency --provider h20 --mode later --out "$out/raw"
.venv/bin/python -m bench.check_target_latency --raw "$out/raw" --archive "$out/checked"
```

`legacy` 使用上轮原始提示，含两个单句和一个 16 题批次。`single` 对每句话单独请求，只收一个动作。两端先做十道相同题，35B 继续做两种编号下的 32 题。`later` 给两端追加相同的八题。`target_short` 用同一份短提示对照 50 题，交替决定是否先运行带约束组。自动评分核对提示原文、档位、时间、版本、动作数量及任务编号。代码围栏、多余动作或格式错误均拒绝，原始输出保留以便复查。

## 新样本实测选卡回退与取消复核

[实验报告](../docs/hybrid.md)对照 35B 的首次判断、校验失败后改问百炼和取消复核。用以下命令从 `server/` 复核归档，离线运行无需模型凭据或 GPU。

```bash
.venv/bin/python -m bench.check_hybrid --recheck docs/hybrid-recheck.jsonl
.venv/bin/python -m pytest -q tests/test_hybrid.py
```

在线复测需要上一节的独立 H20 服务、SSH 本机转发、百炼凭据和本机 CLI。Mac Python 需要 httpx 和 python-dotenv。先检查[合成任务与原话](hybrid_cases.py)，答案只保存在[离线评分器](check_hybrid.py)。运行时只使用这组固定输入，不能调用任何真实管理工具。

```bash
set -eu
umask 077
test -n "$PORT"
test -n "$VLLM_API_KEY"
test -f "$FD_ENV_FILE"
mkdir -p .run
out="$(mktemp -d "$PWD/.run/hybrid.XXXXXXXX")"
python -u -m bench.hybrid --env-file "$FD_ENV_FILE" --out "$out/results.jsonl"
.venv/bin/python -m bench.check_hybrid --archive "$out/results.jsonl"
```

程序先预热一次，再逐条发送 32 次 35B 请求。首个判断无效或提出取消时，再调用一次百炼 Max，最多消耗 32 次百炼请求额度。两端关闭思考，Max 只看到与 35B 相同的任务清单和原话。每题从初始状态重新开始。保留每次响应和实测时间，输出路径必须是新文件。若中途失败，保留现场并另建目录复测。

单独复测[上轮受限短指令的五个错误](../docs/target-latency.md)时，在同一终端、同一测试服务运行下列命令。它重新生成五次 35B 短指令，只在提出取消时交给 Max 单独判断，最多另用五次百炼请求。它与上面 32 条新题的首轮提示不同，单独评分。

```bash
python -u -m bench.hybrid_recheck --env-file "$FD_ENV_FILE" --out "$out/known.jsonl"
.venv/bin/python -m bench.check_hybrid --archive "$out/results.jsonl" --recheck "$out/known.jsonl"
```

## 委派短提示和取消对象

[实验报告](../docs/manage-hints.md)比较 35B 输出、固定提示和错误提示。离线回放在 `server/` 运行 `.venv/bin/python -m pytest -q tests/test_manage_hints.py`。下列在线复测消耗百炼额度，运行环境和凭据见下一节。全程只使用合成数据和内存任务，请在新目录中执行。

```bash
set -eu
umask 077
test -f "$FD_ENV_FILE"
out="$(mktemp -d)/hints"
for stage in front generic paired example conflict check-example check-conflict once-example once-conflict; do
  python -B -u -m bench.manage_hints "$stage" --env-file "$FD_ENV_FILE" --out "$out"
done
```

`front` 交替测试原有提示和带对象示例的提示。可另跑 `revise`、`scope-front`、`mac-front` 和 `short-front`，每组 14 次前台请求。`generic` 使用固定提示。`paired` 和 `example` 分别把其他场景和歧义讲稿的实际委派送入 Max。没有生成委派的样本直接跳过。`conflict` 测试人工指定的错误对象。`check-` 增加后台授权提醒，`once-` 去掉历史末尾的重复提示，两者只重测歧义讲稿。归档中的 `repeat2` 和 `repeat3` 为初次实验重复记录，复现时不必额外请求。不同运行的模型选择可能变化。

## 后台取消和撤回

[两轮结果](../docs/manage-calls.md)使用真实百炼和 CLI 代理。离线核对六份已保存的结果只需在 `server/` 执行下列命令。

```bash
.venv/bin/python -m pytest -q tests/test_manage_calls.py
```

在线复测使用 Mac 上的 Codex CLI、Python 3.13、`mcp==2.3.0`、httpx 和 python-dotenv。把 `FD_ENV_FILE` 设为含百炼密钥的本机文件路径。每个场景使用独立的合成任务和 MCP 进程，最多请求百炼三次，消耗账户额度。只发送合成原话、普通委派 Prompt、工具定义与必要回执。模型只能列出和申请取消合成任务。

```bash
set -eu
umask 077
test -f "$FD_ENV_FILE"
out="$(mktemp -d)"
for scenario in specific ambiguous withdrawn; do
  python -B -u -m bench.manage_calls "$scenario" --receipt-only --env-file "$FD_ENV_FILE" --out "$out"
done
printf '%s\n' "$out"
```

复现首轮时去掉 `--receipt-only` 并新建输出目录。该模式允许生成长报告。首轮撤回场景在第三次调用后仍未返回文本，触发请求上限并以非零状态退出。每次回执已单独保存，检查 JSON 中的 `responses` 和 `withdraw_ms`，不可把退出当成原任务被取消。工具选择可能随复测变化。

## 课题 12 和 13 的 MCP 文件交接与摘要回放

在 `server/` 运行。沿用真实写作实验的 Mac 环境，另用 `mcp==2.3.0` 的 Python 客户端。每个文件服务在独立临时工作目录启动。先让 `codex mcp list --json` 解析工具配置，再由 SDK 依次初始化、列举并调用工具。调用次序由脚本固定，不启动自主 Agent。`smoke` 不需要百炼凭据。

```bash
set -eu
umask 077
python -m bench.handoff smoke
.venv/bin/python -m pytest -q tests/test_handoff.py
```

以下四个实验命令若均顺利跑到请求阶段，将发起五个真实写作或摘要请求，使用百炼账户额度。`FD_ENV_FILE` 指向本地凭据文件。每次报价会生成新编号。为了让摘要对照的区别可复查，后三个命令使用[归档的合成报价](../docs/handoff/quote/history.md)和相同的合成事件，不读用户会话，也不发送新的随机编号。

```bash
set -eu
umask 077
results="$(mktemp -d)"
test -f "$FD_ENV_FILE"
python -u -m bench.handoff quote --env-file "$FD_ENV_FILE" --out "$results/quote"
python -u -m bench.memory_replay --env-file "$FD_ENV_FILE" --out "$results/initial"
python -u -m bench.memory_replay --env-file "$FD_ENV_FILE" --out "$results/retest" --retain-first
python -u -m bench.memory_replay --env-file "$FD_ENV_FILE" --out "$results/retest-medium" --retain-first --effort medium
```

`--retain-first` 从保留的原始前缀开始，使用分行提示。本次 `xhigh` 返回输出超限，命令按预期失败，未发布摘要。使用 `set -e` 时需在核对失败原因后单独执行最后一行。此处对照由人工指定，未把切换思考设置写进自动重试。

`initial/preview.md` 是不考虑篇幅和语义问题的接续预览，专门用来暴露错误。每份回执单独记录输入长度、首段文字、完整应答时间和新事件到达时间。读写工具分别在 [handoff_files.py](handoff_files.py) 和 [handoff.py](handoff.py)，事件回放见 [memory_replay.py](memory_replay.py)。

### 用 H20 上的分词器复查归档

下面用标准输入传送已检查的纯文本。远端 `FD_ENV` 和 `MODEL_PATH` 分别为已有的 Python 环境和可信模型快照。计数脚本只依赖 Python、tiktoken 和 tokenizers。可把 `count_memory.py` 随已有服务包放在远端，或通过 SSH 传递脚本内容。

```bash
python -m bench.count_memory samples docs/handoff > "$results/samples.json"
```

在 H20 上以相同的输入执行以下命令。计数不需要启动 vLLM 或加载 GPU 权重。

```bash
"$FD_ENV/bin/python" -B -I bench/count_memory.py count "$MODEL_PATH" < samples.json
```

本机运行 `python -m bench.memory_replay --review` 可离线复查[归档样本](../docs/handoff.md)。脚本在标准错误输出各份候选被拒绝的原因，在标准输出打印核对后的接续文本。它使用归档的 token 计数。替换输入或答案后须重新分词，不能直接复用计数文件。`preserve_terms` 只针对这份合成采购场景，按指定轮次保留 T0051、T0062 的原话。

## 长图文切换

[课题 13 报告](../docs/context-switch.md)和[逐条记录](../docs/h20-switch.jsonl)都可以在 Mac 的 `server/` 离线核对。第一列 3200 和 0 是追加填充词的个数，还会追加新报价等内容。正式新增分别为 3,266 和 66 个 token。`race` 是在预读期间对旧历史提问，`receipt` 是补回原始结果的复测。

```bash
.venv/bin/python -m bench.check_switch
.venv/bin/python -m pytest -q tests/test_switch.py
```

重做推理时，按[启动说明](../README.md)在一张空闲 H20 开独立的 FlowDive 插件实例，使用自动匹配和 1M 上限，不加载分段计时扩展。以下命令在同一 Linux 主机的 `server/` 运行，沿用服务的 `PORT` 和 `VLLM_API_KEY`。需要 `smoke.py`、`bench/context_switch.py`、`bench/check_switch.py` 及 [history.md](../docs/handoff/retained/history.md)。历史只使用合成材料，所有请求都走本机回环。不要与其他实验同时跑。

```bash
set -eu
umask 077
py="$FD_ENV/bin/python"
results="$(mktemp -d /var/tmp/fd-switch.XXXXXXXX)"
"$py" -u -m bench.context_switch --pilot --seed 520 --reps 1 > "$results/pilot.jsonl"
"$py" -u -m bench.context_switch --seed 521 > "$results/switch-long.jsonl"
"$py" -u -m bench.context_switch --seed 522 --original red --position 12 --race > "$results/switch-longb.jsonl"
"$py" -u -m bench.context_switch --seed 523 --original red --delta 0 > "$results/switch-longc.jsonl"
"$py" -u -m bench.context_switch --seed 524 --position 12 --delta 0 --race > "$results/switch-longd.jsonl"
"$py" -u -m bench.context_switch --seed 522 --original red --position 12 \
    --restore-from "$results/switch-longb.jsonl" > "$results/switch-receipt.jsonl"
"$py" -m bench.check_switch --raw "$results" > "$results/archive.jsonl"
"$py" -m bench.check_switch --archive "$results/archive.jsonl"
```

归档命令按上述文件名补入场景参数。更换参数时同步修改 [PLANS](check_switch.py)，否则元数据会出错。`position` 从 0 开始。每份主样本含 6 轮随机顺序的对照，种子控制请求顺序和系统场景编号。温度为 0 仍可能得到不同摘要。回执复测直接读取本次 522 的摘要，不重新生成。只有原摘要确实漏价时才可据此讨论恢复效果。离线验收会核对边界、重复与缺失、回答、结束状态、时序及缓存计数范围，正确保留下来的错答允许通过。

## 预读期间用户改口

[报告](../docs/prefill-yield.md) · [原始记录](../docs/h20-yield.jsonl)。在 `server/` 离线核对时不需要 GPU。

```bash
.venv/bin/python -m bench.check_yield
.venv/bin/python -m pytest -q tests/test_prefill_yield.py
```

重跑使用上一节同样的独立 H20 实例。还需要 [首轮归档](../docs/h20-switch.jsonl)中的两份固定摘要，以及 [prefill_yield.py](prefill_yield.py)。不调用付费摘要模型。五种策略随机排序，预读只使用已登记图片与合成历史，前台请求从本机回环发出。以下命令按本次测试顺序串行运行。

```bash
set -eu
umask 077
py="$FD_ENV/bin/python"
results="$(mktemp -d /var/tmp/fd-yield.XXXXXXXX)"
"$py" -u -m bench.prefill_yield --seed 522 --pilot > "$results/pilot.jsonl"
"$py" -u -m bench.prefill_yield --seed 522 > "$results/cuta.jsonl"
"$py" -u -m bench.prefill_yield --seed 524 > "$results/cutb.jsonl"
"$py" -u -m bench.prefill_yield --seed 524 --continued > "$results/followb.jsonl"
"$py" -u -m bench.prefill_yield --seed 522 --continued > "$results/followa.jsonl"
cat "$results"/{cuta,cutb,followb,followa}.jsonl > "$results/archive.jsonl"
"$py" -m bench.check_yield --archive "$results/archive.jsonl"
```

`pair` 是两个独立的问答分支。`continued` 把用户改口与旧会话的真实回复一起交给候选。`repair` 为 522 额外保留 T0063 的单例，不计入主对照。校验脚本会报告未答对的记录。若取消未确认、请求没有重叠、改口后未确认暂停、模板计数已变化或对照缺失，需先检查实际记录，不要沿用旧表格的结论。

## 预读中连续打断

[实验报告](../docs/resume-prefill.md) · [主对照](../docs/h20-resume.jsonl) · [旧图错答复测](../docs/h20-resume-evidence.jsonl)。在 Mac 的 `server/` 可以直接离线复查。

```bash
.venv/bin/python -m bench.check_resume
.venv/bin/python -m pytest -q tests/test_resume_prefill.py
```

重跑沿用上一节的独立 1M H20 实例和 [522、524 两份冻结摘要](../docs/h20-switch.jsonl)，另需 [resume_prefill.py](resume_prefill.py) 与 [resume_evidence.py](resume_evidence.py)。使用与[基线](../docs/h20.md)相同的模板、自动匹配和 2,112 块长。回放里的填充词、缓存块、后续输入增量和时间都针对这次环境。更换模型时先核对这些数值。在同一台 Linux 主机的 `server/` 串行运行。

```bash
set -eu
umask 077
py="$FD_ENV/bin/python"
results="$(mktemp -d /var/tmp/fd-resume.XXXXXXXX)"
"$py" -u -m bench.resume_prefill --seed 522 --pilot > "$results/pilot.jsonl"
"$py" -u -m bench.resume_prefill --seed 522 > "$results/tripa.jsonl"
"$py" -u -m bench.resume_prefill --seed 524 > "$results/tripb.jsonl"
cat "$results/tripa.jsonl" "$results/tripb.jsonl" > "$results/archive.jsonl"
"$py" -m bench.check_resume --archive "$results/archive.jsonl"
"$py" -u -m bench.resume_evidence > "$results/proof.jsonl"
```

`--pilot` 只做缩小历史的连通性检查，首次预检后调整了策略，历史预检数据不并入主对照。正式记录中 `fronts` 是三次提问，`steps` 是预读日志，`resume_ms` 是最后一次前台完成并等在途请求收尾后补齐候选所用时间。`idle_pre` 专用于无并发的对照，`after` 是正式切换后的回答。复测脚本重放固定旧图错答场景，每次使用新范围，未重放 44 万 token 的旧会话和前三次并发。重跑产生的记录与已归档结果分开存放。

## 跨机传图与取消

[报告](../docs/mac-wire.md) · [逐条数据](../docs/mac-wire.jsonl)。离线校验从 `server/` 运行，不需要模型或字体。

```bash
.venv/bin/python -m bench.check_wire
.venv/bin/python -m pytest -q tests/test_wire.py
```

重跑使用一台 Mac 与一台按[启动说明](../README.md)准备的独立 H20。H20 仅启动标准 FlowDive 插件，保持回环监听。Mac 上使用已授权的本地 SSH 转发，将 `PORT` 设为本机转发端口，单独注入同一临时 `VLLM_API_KEY`。所有 HTTP 连接共用一条隧道，正式对照不包含 SSH 登录和隧道建立时间。Mac 端实测 Python 3.12.7、HTTPX 0.29.0、Pillow 13.0.0、系统 Menlo 字体。只有合成画面，不读取用户桌面或执行模型返回的动作。

```bash
set -eu
umask 077
test -n "$PORT" && test -n "$VLLM_API_KEY"
py="$PWD/.venv/bin/python"
mkdir -p "$PWD/.run"
results="$(mktemp -d "$PWD/.run/wire.XXXXXXXX")"
"$py" -u -m bench.wire --pilot > "$results/pilot.jsonl"
"$py" -u -m bench.wire > "$results/main.jsonl"
"$py" -u -m bench.wire_interrupt --pilot > "$results/bargepilot.jsonl"
"$py" -u -m bench.wire_interrupt > "$results/barge.jsonl"
"$py" -u -m bench.wire_lead > "$results/lead.jsonl"
"$py" -u -m bench.wire_interrupt --occupied > "$results/occupied.jsonl"
cat "$results"/{main,barge,lead,occupied}.jsonl > "$results/archive.jsonl"
"$py" -m bench.check_wire --archive "$results/archive.jsonl"
```

`frame` 使用同图不同编码或连接设置，`lead` 的 `wake_ms` 是模拟语音定稿时刻。`interrupt` 覆盖旧生成尚未结束时换图，`occupied` 再加入在途的过渡画面。`sent_ms` 和 `cancel_sent_ms` 分别是客户端写完请求体和取消请求头的回调，不代表服务器收到数据的时刻。`ack_ms` 为取消的首次 HTTP 回执，另有 `state` 核对最终状态。`*_new` 来自 HTTPX 连接事件，仅表示本次请求新建了 TCP 连接。归档不含密钥、原始截图或服务地址。中途超时、断流或缺失场景时应保留故障记录，不能把不完整的批次当成全部结果。

## 跨轮流水线

[报告](../docs/pipeline.md) · [四步任务数据](../docs/mac-pipeline.jsonl) · [执行前检查](../docs/mac-pipeline-guards.jsonl)。在 `server/` 离线校验只需测试环境。

```bash
.venv/bin/python -m bench.check_pipeline
.venv/bin/python -m pytest -q tests/test_pipeline.py
```

重跑使用与[跨机传图](../docs/mac-wire.md)相同的独立 H20 实例、SSH 转发和客户端凭据。Mac 端需要 AppKit 图形会话和安装 PyObjC 的 Python。测试只允许不可见的进程内面板，复用 [mac_panel.py](mac_panel.py) 检查回调和像素。以下命令从 Mac 的 `server/` 执行，`python` 指向图形测试环境。

```bash
set -eu
umask 077
test -n "$PORT" && test -n "$VLLM_API_KEY"
mkdir -p .run
results="$(mktemp -d "$PWD/.run/pipeline.XXXXXXXX")"
python -u -m bench.pipeline --pilot > "$results/pilot.jsonl"
python -u -m bench.pipeline > "$results/chains.jsonl"
python -u -m bench.pipeline_guard > "$results/guards.jsonl"
.venv/bin/python -m bench.check_pipeline --archive "$results/chains.jsonl" --guards "$results/guards.jsonl"
```

`--pilot` 只跑第一组位置序列，不计入正式结果。主对照有 4 条位置序列和 12 种场景组合。每个 `steps` 元素包含上一正确回调到本次回调的 `gap_ms`、目标设置到回调的 `click_ms`、效果核实的 `confirm_ms` 和在途流收尾的 `release_ms`。首步没有相邻间隔。提前生成失效时，`stale` 保存旧输出，`reply` 指向实际选中的输出。只有实际选中的图和回答进入下一轮。记录正常结束前的最后内容片段用于估算时间，不能作为派发许可。

## 连续语音与插话

[实验报告](../docs/voice-loop.md) · [两轮记录](../docs/mac-voice-loop.jsonl)。在 `server/` 离线复核无需声卡、账户或 H20。

```bash
.venv/bin/python -m bench.check_voice_loop
.venv/bin/python -m pytest -q tests/test_voice_loop.py
```

实测沿用单句语音实验的 Mac 环境、`FD_SYNTH_WAV`、H20 回环转发和 `VLLM_API_KEY`。客户端还需 python-dotenv。可以从环境读取 `DASHSCOPE_API_KEY`，也可传入 `--env-file "$FD_ENV_FILE"` 只取该字段。每次正式批次会调用百炼 12 个 ASR 会话、24 次 TTS，预跑另计。文件只含合成台词、指令、时序和计数。

```bash
set -eu
umask 077
test -n "$PORT" && test -n "$VLLM_API_KEY" && test -n "$DASHSCOPE_API_KEY"
mkdir -p .run
results="$(mktemp -d "$PWD/.run/voice-loop.XXXXXXXX")"
python -u -m bench.voice_loop --pilot --wav "$FD_SYNTH_WAV" > "$results/pilot.jsonl"
python -u -m bench.voice_loop --wav "$FD_SYNTH_WAV" > "$results/loops.jsonl"
.venv/bin/python -m bench.check_voice_loop --archive "$results/loops.jsonl"
```

每行代表一条独立 ASR 连接。`rep` 标识两屏的蓝键位置组合，`policy` 为等队列排空、云端开口事件清空或本地有声帧清空。随机种子 173。试验中断保留失败行，缺组或重复组无法通过整批校验。第二轮和第一轮用同一上下文，首次操作已经核实。程序只调用自身离屏控件，不操作系统桌面。

## 语音中间稿与候选点击

[实测分析](../docs/voice-draft.md) · [百炼事件记录](../docs/draft-asr.jsonl) · [Mac / H20 回放](../docs/mac-voice-draft.jsonl)。在 `server/` 目录离线复核，不会访问设备或网络。

```bash
.venv/bin/python -m bench.check_voice_draft
.venv/bin/python -m pytest -q tests/test_voice_draft.py
```

在线回放使用前文的 Mac 图形环境、H20 测试服务、SSH 转发和 `VLLM_API_KEY`。默认读取已归档的固定时间序列，重复对照无需再次调用百炼。程序仅输出到标准输出，避免覆盖原始记录。

```bash
set -eu
umask 077
test -n "$PORT" && test -n "$VLLM_API_KEY"
mkdir -p .run
results="$(mktemp -d "$PWD/.run/draft.XXXXXXXX")"
python -u -m bench.voice_draft --pilot > "$results/pilot.jsonl"
python -u -m bench.voice_draft > "$results/replay.jsonl"
.venv/bin/python -m bench.check_voice_draft --archive "$results/replay.jsonl"
```

另行采集新录音事件时，使用上节固定的合成 WAV 和百炼环境凭据，运行 `python -u -m bench.draft_traces --wav "$FD_SYNTH_WAV" > "$results/new-asr.jsonl"`。这一步调用 12 次 ASR，也可用 `--env-file "$FD_ENV_FILE"`。回放时通过 `--traces "$results/new-asr.jsonl"` 指定新记录。先检查静音、断句与识别文本，归档用的校验器只接受本实验的语音段和按钮语义。事件切分发生变化时需单列结果。

回放按本地第一次开口对齐，保留实际语音事件间隔。三种策略共享同一份识别轨迹，顺序由种子 424 决定。每个场景使用独立作用域，每个识别段使用独立的短历史。时间单位均为毫秒。`candidate` 是提前生成的结果，`direct` 是定稿后才发起的结果，`use` 表示选中候选进入派发检查。只有 `status=sent` 且回调与重绘均通过才算点击。按会话另计先点蓝色再改点绿色的多余操作。

## 自适应预读

[实验报告](../docs/adaptive.md) · [离屏操作和整卡计量](../docs/mac-adaptive.jsonl) · [语音时间轴](../docs/draft-asr.jsonl)。在 `server/` 下离线复算无需 GPU、桌面或账户。

```bash
.venv/bin/python -m bench.check_adaptive
.venv/bin/python -m pytest -q tests/test_adaptive.py
```

跨机复测沿用上文独立的单卡 H20、回环端口转发、`PORT` 和 `VLLM_API_KEY`，不再调用百炼。先把 [gpu_window.py](gpu_window.py) 放入同一测试实例的独立目录。用安装了 pynvml 的远端 Python 运行。计量进程从标准输入读取 `begin`、`end`，每个窗口只接受同一个 GPU 计算进程，标准输入关闭后退出。启动前确认 GPU 上唯一的计算进程属于本轮测试。Mac 端 `FD_METER` 只指定计量命令，不携带任何凭据，不与模型连接共用标准输入。

```bash
set -eu
umask 077
test -n "$PORT" && test -n "$VLLM_API_KEY"
FD_METER="ssh -T $FD_HOST $FD_REMOTE_PYTHON -u $FD_REMOTE_DIR/bench/gpu_window.py $GPU"
mkdir -p .run
out="$(mktemp -d "$PWD/.run/adaptive.XXXXXXXX")"
python -m bench.adaptive --pilot --meter "$FD_METER" > "$out/pilot.jsonl"
python -m bench.adaptive --meter "$FD_METER" > "$out/main.jsonl"
.venv/bin/python -m bench.check_adaptive --archive "$out/main.jsonl"
```

预跑与正式批次分开。每批先做两次长度校准，正式批次还含 120 条 `sample` 和 12 条 `meter`。每个策略每轮独立计量十次点击，最后一条计量记录覆盖它前面的十条记录。仅验证操作时可省略 `--meter`，此类输出不能通过整批计量校验。

回放零点是本组画面首次可用。相对时间为毫秒，`clock.end` 对应最后一帧有声输入，`clock.final` 为预计定稿，`wake_ms` 为实际处理定稿。每次观察中的 `index` 对应本组画面版本。NVML 原始采样点是从本窗口开始的微秒数和整卡 GPU 利用率百分数，`energy_mj` 为能量计差值，单位毫焦耳。

## 停说后补读

[实测分析](../docs/last-frame.md) · [Mac 回放和计量窗口](../docs/mac-tail.jsonl)。从 `server/` 目录离线核对，无需 Mac 图形环境或 GPU。

```bash
.venv/bin/python -m bench.check_tail
.venv/bin/python -m pytest -q tests/test_tail.py
```

在线回放沿用上一节的 `PORT`、`VLLM_API_KEY` 和 `FD_METER`。客户端只调用隔离的 H20 服务，语音时序直接读取已归档的固定记录。

```bash
set -eu
umask 077
test -n "$PORT" && test -n "$VLLM_API_KEY" && test -n "$FD_METER"
mkdir -p .run
out="$(mktemp -d "$PWD/.run/tail.XXXXXXXX")"
python -m bench.adaptive --tail --pilot --meter "$FD_METER" > "$out/pilot.jsonl"
python -m bench.adaptive --tail --meter "$FD_METER" > "$out/main.jsonl"
.venv/bin/python -m bench.check_tail --archive "$out/main.jsonl"
```

种子 812。正式批次包含两条长度校准、126 次动作、九个独立计量窗口。每条观察用 `tail` 标明是否为 VAD 停说事件后的补读，`stop_ms` 是实际处理停说事件的时间。按同轮、同场景和相同历史配对，正数表示相对不补读少等的毫秒数。校验器复核版本、派发时序、补读次数和能量采样覆盖范围。
