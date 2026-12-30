# 提示词与动作

用户在浮条里用自然语言表达需求，前台模型输出简短的英文动作。启动前设置 `FLOWDIVE_LANGUAGE=zh` 或 `FLOWDIVE_LANGUAGE=en` 选择界面和提示词语言，默认中文。

## 四种模型职责

| 角色 | 预期结果 | 原始提示词 |
| --- | --- | --- |
| 前台 | 针对最新画面的一条完整动作 | [动作提示词](../../../agent/src/flowdive/builtin/prompts/zh/foreground.md) |
| 复核 | 结论、证据和必要的下一步 | [复核提示词](../../../agent/src/flowdive/builtin/prompts/zh/review.md) |
| 委派 | 简报和可选的长文交付物 | [任务提示词](../../../agent/src/flowdive/builtin/prompts/zh/delegate.md) |
| 压缩 | 保留目标、证据、限制和未完成事项的记忆 | [记忆提示词](../../../agent/src/flowdive/builtin/prompts/zh/compact.md) |

## 怎样读一段操作记录？

下面每一行分别代表一个步骤，用于解释内部协议。在浮条中直接说出需求即可。

| 模型输出示例 | 控制器需要的条件 |
| --- | --- |
| `delegate:比较办公椅报价` | 已授权后台，有可供比价的材料 |
| `key:cmd+end` | 当前是目标 Word 文档，键盘输入目标有效 |
| `wait:D7` | 已登记编号为 D7 的任务，确实需要等待该任务结果 |
| `key:cmd+s` | 目标文档中已出现需要保存的修改 |

[指令解析器](../../../agent/src/flowdive/components/foreground/commands.py)会拒绝一次回复中的多条指令。开启 Slow 后，[复核逻辑](../../../agent/src/flowdive/components/foreground/review.py)会检查实际变化。单凭按键回执无法证明保存成功，[Word 实测](examples.md)还会独立读回磁盘文件。
