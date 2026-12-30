# 参与开发

Swift 应用和 Python 控制器都在 Mac 上运行，控制器通过 HTTPS 调用百炼。[Linux vLLM 插件](../../../server/README.md)属于独立实验。开发 Mac 应用不需要部署 Linux 服务。

| 改动 | 从哪里开始 |
| --- | --- |
| 截图与输入 | [Swift 执行器](../../../macos/FlowDive/Desktop/ActionExecutor.swift) |
| 语音打断和任务卡 | [应用会话](../../../macos/FlowDive/Agent/SessionModel.swift) |
| 前台单轮执行 | [决策循环](../../../agent/src/flowdive/components/foreground/turn.py) |
| 后台任务与取消 | [Codex 调度器](../../../agent/src/flowdive/components/background/codex.py) |
| 历史、快照和恢复 | [会话记录](../../../agent/src/flowdive/components/session/local.py) |

## 验证改动

[安装完成](start.md)后，用 `make check` 检查控制器代码和格式。在 Mac 运行 `make test` 可以覆盖原生离屏联调。只改一个模块时也能先跑对应的测试文件。

```bash
.venv/bin/python -m pytest -q agent/tests/test_compaction.py
```

[贡献指南](../../../CONTRIBUTING_ZH.md)说明怎样脱敏、提供验证结果和提交 PR。较大的改动请先看[路线图](../../../ROADMAP.md)。

## 维护文档

网站内容来自中英文 README 和 `docs/guide/` 下的对应指南。修改项目概览、标语或首页示例时，请直接编辑两份 README。使用 Node 22.13 或更高版本运行 `make docs`，再用 `npm --prefix github-pages run preview` 本地预览。详见[站点说明](../../../github-pages/README.md)和[工程文档](../../../docs/index.md)。

[跟踪提示词](prompts.md) · [复现示例](examples.md) · [核对实测数据](results.md)
