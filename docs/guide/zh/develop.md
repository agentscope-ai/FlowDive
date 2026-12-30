# 参与 FlowDive 开发

可以先在本机跑通一条点击指令，再决定要改哪一层。下面的第一个测试不调用模型，也不会移动鼠标。

## 准备开发环境

开发需要 macOS 14+、Python 3.12 和带 Swift 5.10+ 的 Xcode 命令行工具。从仓库根目录创建环境并运行指令测试。

```bash
python3.12 -m venv .venv
make setup
.venv/bin/python -m pytest -q agent/tests/test_commands.py -k action_payload
```

[指令测试](../../../agent/tests/test_commands.py)会把 `click:7,21` 解析成左键点击，检查坐标和按钮。看到用例通过后，运行 `make build` 检查应用配置并生成 `macos/.build/FlowDive.app`。Makefile 自动选择项目的 `.venv`，无需手动激活。

要操作真实桌面，按[安装指南](start.md)配置模型，在同一终端运行 `source .env && make app`。Swift 应用会启动本机 Python 控制器，后者调用配置的 Responses API。开发 Mac 应用无需部署[实验性 Linux 插件](../../../server/README.md)。

## 从一次点击找到代码

| 要查的问题 | 代码入口 |
| --- | --- |
| 谁决定下一步？ | [前台循环](../../../agent/src/flowdive/components/foreground/turn.py)收集画面并调用模型，再由[指令解析器](../../../agent/src/flowdive/components/foreground/commands.py)检查动作和坐标。 |
| 为什么没有点下去？ | 先沿[本机 WebSocket](protocol.md)核对帧和动作编号，再看 [Swift 执行器](../../../macos/FlowDive/Desktop/ActionExecutor.swift)在哪一步拦下了动作。 |
| 用户插话后谁暂停？ | [应用会话](../../../macos/FlowDive/Agent/SessionModel.swift)控制输入和界面，[Python 会话](../../../agent/src/flowdive/components/foreground/desktop.py)处理打断和接续。 |
| 重开会话能恢复什么？ | [本地记录](../../../agent/src/flowdive/components/session/local.py)保存事件和截图，[快照导出](../../../agent/src/flowdive/components/session/snapshot.py)整理交给后台的材料。 |
| 如何换后台框架？ | 从 [Background Harness 适配指南](harness.md)开始，查看执行、工具授权、取消和交付。 |

## 验证改动

| 改动范围 | 在仓库根目录运行 |
| --- | --- |
| 控制器代码和格式 | `make check` |
| 历史压缩 | `.venv/bin/python -m pytest -q agent/tests/test_compaction.py` |
| Swift 与 Python 联调 | `.venv/bin/python tests/e2e/native.py`，用本机模拟模型服务和离屏输入框验证 |
| 提交前回归 | `make test`，包含控制器、实验插件和端到端测试 |

常规测试无需模型密钥。`make test-live` 会请求配置的真实服务，可能收费。报告问题时请附上最小复现步骤、验证结果和未测范围，移除密钥、私人路径和屏幕内容。较大的改动先看[路线图](../../../ROADMAP.md)和[贡献指南](../../../CONTRIBUTING_ZH.md)。

## 维护文档

首页示例和项目概览来自两份 README。指南在 `docs/guide/zh/` 和 `docs/guide/en/` 中成对维护。安装 Node 22.13+ 和 npm 后，可在仓库根目录构建并预览。

```bash
make docs
npm --prefix github-pages run preview
```

[站点说明](../../../github-pages/README.md) · [工程文档](../../../docs/index.md) · [模型角色](prompts.md) · [实测示例](examples.md) · [评测结果](results.md)
