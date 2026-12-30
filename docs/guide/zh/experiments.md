# H20 前缀复用实验

连续看四张不同的截图，能不能只处理一次相同的历史？在一组 H20 对照中，提前读取历史让**累计预读时间减少约 23.7%**，但正式请求到首段文字只相差 **0.46 ms**。两个数字来自不同的计时段。

这是独立的 Linux 推理实验。默认 Mac 应用通过 Responses API 调用模型。用户开口时，Mac [在本地准备历史和截图](workflow.md)，无需部署 H20 服务，也无法据此推断远端 KV 缓存命中。

## 历史不变，连续换四张图

[实验环境](../../../server/docs/h20.md)为单张 H20、Qwen4-35B-A3B-FP8、vLLM 和 FlowDive 插件 0.1.0。固定约 1,600 个历史 token，依次送入红、蓝、黄、绿四张合成图，只问最后一张的颜色。每帧都等上一帧处理完再发送。

[对照脚本](../../../server/smoke.py)改变两个条件。匹配粒度使用默认 `auto` 或允许按 64 个 token 匹配。每组都预读四次图文（`image_end`），其中一半在第一张图之前额外预读一次纯历史（`history_end`）。去掉热身后每种组合各测三轮，下表时间取中位数。

| 匹配粒度 | 先读历史 | 每帧复用的 token | 累计预读 | 首段文字 |
| --- | --- | ---: | ---: | ---: |
| auto | 否 | 0 | 840.42 ms | 91.57 ms |
| auto | 是 | 0 | 934.26 ms | 90.85 ms |
| 64 | 否 | 0 | 839.70 ms | 91.93 ms |
| 64 | 是 | 1,600 | 640.66 ms | 91.47 ms |

- **累计预读**（`observe_ms`）把各次服务端预读耗时相加，包括额外那次纯历史预读。
- **首段文字**（`first_text_ms`）从客户端发出正式请求开始，到收到第一段非空文字为止。此前的预读已结束。

[12 条记录](../../../server/docs/h20-changing.csv)的最终回答都通过了绿色检查。默认设置下，这段历史短于 2,112 个 token 的缓存块，额外预读反而多花 93.84 ms。只有匹配粒度为 64 **且在共同历史末尾完成一次预读**时，四帧才都复用了这段历史。这里没有测实时丢帧、语音、跨机传输或并发负载。

## 缓存命中更多，回答就更快吗？

[同图对照](../../../server/docs/h20-prefix.csv)中，短样本每种设置各测 8 次。改用 64 后，正式请求命中数从 0 增至 960，首段文字中位数从 88.11 ms 变为 89.96 ms。将图片换成另一种颜色后，短、长样本共 32 次均未复用旧图，回答都符合新图。[完整实验记录](../../../server/docs/prefix.md)保留了 `auto` 作为默认设置。

## 接近百万 token 时，分词占多少时间？

[另一组实验](../../../server/docs/latency.md)保持 KV 设置不变，每次仍上传完整历史，只切换是否复用相同长文本的分词结果。在 999,050 个输入 token 下，每个条件测 20 次。时间为正式请求到首段文字的中位数，正确性要求答案去掉首尾空白、忽略大小写后恰好为 `green`。

| 输入 | 重新分词 | 复用分词 | 正确次数（重新 / 复用） |
| --- | ---: | ---: | ---: |
| 重复文本 | 412.93 ms | 217.31 ms | 19/20 · 16/20 |
| 文本和两张图 | 431.99 ms | 237.58 ms | 20/20 · 20/20 |

[稳定性数据](../../../server/docs/h20-stability.csv)中，纯文本两组均有错答。样本不足以归因，也无法据此推断桌面任务成功率。双图题只考查最新颜色。

## 如何复核？

在仓库根目录运行以下命令，用 Python 标准库重算四组中位数。无需 GPU 或密钥。看 `observe_hits` 核对每帧复用量，`cached_tokens` 单独记录最终请求的命中数。

```bash
python3 - <<'PY'
import csv
from collections import defaultdict
from statistics import median

groups = defaultdict(list)
with open("server/docs/h20-changing.csv", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        groups[row["match_unit"], row["history_first"]].append(row)

assert len(groups) == 4
for key, rows in groups.items():
    assert len(rows) == 3
    times = [median(float(r[k]) for r in rows) for k in ("observe_ms", "first_text_ms")]
    hits = {r["observe_hits"] for r in rows}
    print(*key, hits, *times)
PY
```

要在硬件上复跑，按[独立服务安装说明](../../../server/README.md)配置 Linux 环境。依照[前缀实验步骤](../../../server/docs/prefix.md)，先后用 `FD_PREFIX_MATCH_UNIT=64` 和 `auto` 启动两个全新实例，每次只运行一个。用 `smoke.py prefix` 和 `smoke.py changing` 复核同图和换图。长文本分词另按[分段计时指南](../../../server/bench/README.md)复跑。

[桌面端评测](results.md) · [更多推理实验](../../../server/docs/research.md)
