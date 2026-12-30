# 动作速查

用户在浮条里说「把数量填成 12」即可。下列 **15 个动词**供查阅 Fast 的输出和会话记录。每一步只允许一条单行指令。先点击数量框，再根据新截图输入，这算两步。一次输出多行时，[解析器](../../../agent/src/flowdive/components/foreground/commands.py)会整条拒绝。

## 打开应用与定位

| 示例 | 用途 |
| --- | --- |
| `open:Microsoft Word` | 打开或激活应用。也可用完整 HTTP(S) 网址、绝对路径或 `~/` 路径 |
| `show:832,210` | 短暂画圈，鼠标不动。标注成功即结束本轮 |
| `click:832,210` | 左击。右击追加 `,right`，双击追加 `,double`，左击省略后缀 |
| `hover:832,210` | 移动鼠标到目标上方 |
| `drag:120,80->420,260` | 从第一点拖到第二点，两端都要在画面内 |
| `scroll:832,210,down` | 在目标位置向下滚动，向上用 `up` |

坐标取**最新截图**的整数像素。左上角是 `0,0`，向右增加 x，向下增加 y。1280 × 736 的截图右下角是 `1279,735`。切换窗口后重新定位。箭头尖端和 `cursor` 提示只表示截图时的指针位置。

优先用应用正式名称。若 `open` 返回 `app_not_found`，检查全名。若返回 `app_ambiguous`，根据候选和用户要求区分，仍不确定就提问。

## 键盘和文字

| 示例 | 用途 |
| --- | --- |
| `key:cmd+shift+p` | 发送组合键。单独回车写 `key:return` |
| `type:"第一行\n第二行"` | 向已聚焦的控件输入两行文字，末尾不自动回车 |

- **按键**用小写。一个主键前可以加 `cmd`、`ctrl`、`shift`、`alt`、`fn`，每个修饰键最多一次。主键支持字母、数字、`f1` 到 `f12` 和 [Mac 键表](../../../macos/FlowDive/Desktop/Input.swift)中的命名键。
- **输入内容**用非空 JSON 字符串。引号内的首尾空格会保留，换行写 `\n`，双引号写 `\"`。例如数量框已聚焦时用 `type:"12"`。按模板填写要用来源中的实际值，缺少必填值时先核对再提问。

## 回答、委派与结束

| 示例 | 用途 |
| --- | --- |
| `say:最低总价为 540 美元。` | 显示回答，默认结束本轮 |
| `ask:要填写哪份采购表？` | 询问缺失信息，等用户回答 |
| `delegate:比较含运费总价` | 登记后台任务。也可用简短要求查询、修改或取消任务 |
| `wait` 或 `wait:D1` | 前者等 0.5 秒再观察，后者等待已登记的 D1 交付 |
| `hold` | 暂停前台操作，用户可以点「恢复」 |
| `stop` | 取消当前前台任务。已发出的输入仍可能生效 |
| `done` | 操作目标已满足，默认结束本轮 |

`[task D1 registered]` 只表示任务已登记。任务编号来自登记回执，确实需要结果且没有其他事可做时才等待。[查看委派流程](tasks.md)。

默认只用 Fast，回答后无需追加 `done`。开启额外复核时，`say` 和 `done` 都会触发 Slow 核对。[查看各角色提示词](prompts.md)。

## 怎样读动作回执？

| 回执 | 接下来查什么 |
| --- | --- |
| `sent` | Mac 已发出输入。看新截图确认数量框里是否真的出现了 `12` |
| `not_run` | 输入未发出。先看原因，例如 `target_changed` 表示目标区域变化，需要重新定位 |
| `unknown` | 输入已开始，可能只完成了一部分。默认暂停，先检查屏幕，避免重复输入 |

界面没有立即变化时，[前台提示词](../../../agent/src/flowdive/builtin/prompts/zh/foreground.md)要求先 `wait`，距上次输入不足 1 秒时避免重试或改用其他方法。按下保存键后还要检查弹窗和错误提示。[查看打断与恢复](workflow.md)。

## 离线解析一次点击

按[安装指南](start.md)创建 `.venv` 并安装依赖后，在仓库根目录运行。只检查格式和坐标，不连接模型，也不会移动鼠标。

```bash
.venv/bin/python - <<'PY'
from flowdive.components.foreground.commands import parse_output

line, action = parse_output("click: 7, 21", width=1280, height=736)
assert line == "click:7,21"
assert (action.x, action.y, action.button) == (7, 21, "left")
print(action.model_dump(exclude_none=True))
PY
```

结果包含 `'button': 'left'`。把横坐标改成 `1280` 会得到 `out_of_bounds`。更多边界条件见[解析器测试](../../../agent/tests/test_commands.py)。
