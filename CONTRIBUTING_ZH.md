# 参与 FlowDive 开发

[English](CONTRIBUTING.md) · [快速开始](docs/guide/zh/start.md) · [路线图](ROADMAP.md)

优先提交能单独验证的小改动。增加桌面动作、修改权限或接入新模型时，建议先在 Issue 说明预期行为。敏感问题请走[私密报告渠道](SECURITY.md)。

## 准备环境

使用 Python 3.12。Swift 测试和应用构建需要 Mac 及 Swift 5.10 或更高版本。默认测试不需要模型密钥。

```bash
python3.12 -m venv .venv
make setup
make check
make test
```

| 改动 | 验证方法 |
| --- | --- |
| 控制器 | `.venv/bin/python -m pytest -q agent/tests` |
| 可选推理插件 | 分别运行 `.venv/bin/python -m pytest -q server/tests` 与 `.venv/bin/python -m pytest -q tests/e2e` |
| 消息、输入或语音 | 接口变化时同步更新[共享样例](tests/fixtures/desktop.jsonl)。在 macOS 运行 `.venv/bin/python tests/e2e/native.py`。 |
| 文档 | 同步更新[英文](docs/guide/en/start.md)和[中文](docs/guide/zh/start.md)指南。按[站点说明](github-pages/README.md)执行 `make docs`。 |

不要把 `make test-live` 加入常规 CI。它需要私有配置，可能产生调用费用。

## 提交 PR

1. 修复问题时，补充能复现错误的用例，或说明如何使用合成输入重现。
2. 保持 Mac 和 Python 两端协议一致。一张截图只允许派发一次操作，用户应能随时停止。
3. 说明用户可见变化、验证命令、跳过的检查，以及是否会增加离开 Mac 的数据。
4. 检查改动中是否有密钥、个人目录、原始对话或截图。示例使用虚构内容。涉及界面时请提供脱敏的深浅色预览。

SVG 使用透明背景、英文标注和动画，关闭动画时也应能读懂。添加第三方素材前请注明来源，确认允许再分发。
