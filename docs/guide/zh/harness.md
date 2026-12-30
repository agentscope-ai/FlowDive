# 接入其他 Background Harness

Background Harness（后台执行框架）接收一份会话快照，执行委派或生成历史摘要。前台负责检查授权、登记任务、记录结果和决定下一步桌面操作。**更换框架需要实现 [`BaseBackground`](../../../agent/src/flowdive/components/background/base.py) 并注册组件。** `.env` 中的模型配置只决定连接方式和模型选择。现有实现的依赖见[运行方式](../../../docs/delegate.md#运行方式)。

## 1. 看一次交接

假设用户说「比较两份报价，先别下单」。[前台控制器](../../../agent/src/flowdive/components/foreground/desktop.py)登记 `D1`，将当前可见记录导出到 `sessions/<session>/tasks/D1/v1/`。下面是它调用适配器时传入的值，`directory` 指向这份快照。

```python
brief = await background.run(
    session_id, "D1", "Compare quotes", directory,
    model=request.model,
    user_text=request.text,
    edits_closed=edits_closed,
)
```

- `hint` 是简短的任务名。用户原话保存在 `user_text`，约束和证据还要从 `history.md` 及其链接的 `materials/` 中读取。
- `model` 沿用发起任务时的选择。运行中的任务保持原模型。
- `edits_closed` 是这一轮共享的 `asyncio.Event`。用户开口、发出新指令、停止或已有一次成功修改后，旧指令不能再修改其他任务。

历史压缩调用同一个 `run`，传入 `task="compact"` 和 `compact=True`。适配器只返回候选摘要，前台检查它对应的历史范围后才决定是否采用。

## 2. 实现四个方法

| 方法 | 要保证的行为 |
| --- | --- |
| `async run(...)` | 用 `(session, task)` 标识活动任务，绑定本次执行的工具权限。成功返回字符串，失败抛出异常，取消时清理资源并传播 `CancelledError`。 |
| `cancel(session, task)` | 同步返回是否受理。先阻止迟到结果交付，等执行器清理结束后再释放名额。 |
| `materials(grant)` | 核验宿主注入的执行令牌，返回当前任务的快照目录。拒绝已过期、已取消或被替换的执行。 |
| `manage(request)` | 只列出同一会话的其他活动委派。修改或取消前核对最近一次列表、目标版本、用户原话、唯一目标和修改权限。 |

复用 [`read_material`](../../../agent/src/flowdive/steps/read_material.py) 读取 `history.md` 或 `materials/` 下的相对路径。宿主注入 `grant`，模型只提供路径和可选偏移量。读取文本遇到 `[next offset=16384]` 时按提示继续读取同一文件。图片从偏移量 0 读取。

将 [`manage`](../../../agent/src/flowdive/steps/manage.py) 限定在普通委派。比如用户明确要求「取消 D1」，管理任务先用 `list` 获取版本，再传入相应的[请求字段](../../../agent/src/flowdive/schema/task.py)。只有简短提示、没有用户原话时不能取消。

```json
{"action":"cancel","task_id":"D1","revision":1,"subject":"D1"}
```

## 3. 交付可验证的结果

普通委派返回简报，长文可放在独占一行的 `---` 后。下面的例子可直接用项目 Python 运行，只在临时目录写入测试材料。

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from flowdive.components.background.delegate import deliver

with TemporaryDirectory() as temp:
    root = Path(temp)
    brief = deliver(root, 1, "A costs less.\n---\nA: $100\nB: $125")
    out = root / "attempt-1" / "out"
    assert (out / "result.md").read_text() == brief
    assert (out / "artifact.md").read_text() == "A: $100\nB: $125"
    print(brief)
```

[交付函数](../../../agent/src/flowdive/components/background/delegate.py)会把 `artifact.md` 的链接附在简报后。原始简报最多 4,096 个字符，附件正文最多 256,000 个字符。压缩用 [`candidate`](../../../agent/src/flowdive/components/background/compact.py) 写入 `summary.md`，最多 16,384 个字符。调用这些函数前，适配器要拒绝未完成、空白或含空字符的结果。普通任务可能已经写过文件，连接中断后不可自动重放。

## 4. 注册并验证

1. 在 `components/background/` 中实现适配器，用 `@register("team_background")` 注册。在[应用入口](../../../agent/src/flowdive/application.py)把模块加入 `FlowDive.backends`，按新框架调整 `configure` 中的服务初始化和角色提示词加载逻辑。
2. 在[组件配置](../../../agent/src/flowdive/builtin/config/default.yaml)将 `components.background.default.backend` 设为同名值，按实现更新 `refs`、`settings` 和工具绑定。保留两个内部 Job 的 `expose: false`。
3. 参照[后台测试](../../../agent/tests/test_background.py)的 `pool` 和 `Preview` 注入新实现，并在[注册测试](../../../agent/tests/test_api.py)中核对默认组件。先用模拟结果验证正常交付，再覆盖取消后迟到、跨会话访问和过期令牌。

```bash
.venv/bin/python -m pytest -q agent/tests/test_api.py agent/tests/test_background.py agent/tests/test_compaction.py
```

后台权限默认关闭。当前普通委派最多同时运行 10 个，可用原生工具执行命令、联网和读写快照外的文件。只读压缩同时最多 1 个，仅开放 `read_material`。新框架上线前请核对[权限范围](privacy.md)和[结果接续时机](tasks.md)。
