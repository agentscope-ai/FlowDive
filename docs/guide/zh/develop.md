# 参与开发

Swift 应用和 Python 控制器都在 Mac 上运行，控制器调用配置的 Responses API 服务。[Linux 服务插件](../../../server/README.md)属于独立实验。开发 Mac 应用不需要部署 Linux 服务。

| 改动 | 从哪里开始 |
| --- | --- |
| 截图与输入 | [Swift 执行器](../../../macos/FlowDive/Desktop/ActionExecutor.swift) |
| 语音打断和任务卡 | [应用会话](../../../macos/FlowDive/Agent/SessionModel.swift) |
| 前台单轮执行 | [决策循环](../../../agent/src/flowdive/components/foreground/turn.py) |
| 后台任务与取消 | [BaseBackground 接口](../../../agent/src/flowdive/components/background/base.py) |
| 历史、快照和恢复 | [会话记录](../../../agent/src/flowdive/components/session/local.py) |

## 接入其他 Background Harness

Background Harness（后台执行框架）负责运行委派和历史压缩。现有实现的依赖见[运行说明](../../../docs/delegate.md#运行方式)。接入其他框架需要编写 `BaseBackground` 适配器，在[应用入口](../../../agent/src/flowdive/application.py)注册并调整初始化逻辑，再更新[组件配置](../../../agent/src/flowdive/builtin/config/default.yaml)和工具绑定。仅修改 `.env` 无法切换执行框架。

| 接口 | 适配器的职责 |
| --- | --- |
| `run` | 按会话、任务编号、提示、快照目录和本轮模型异步执行。普通委派返回简报，`compact=True` 返回候选摘要。 |
| `cancel` | 按会话和编号请求取消，返回是否受理。清理结束后再释放并发名额。 |
| `manage` | 只列出同一会话的其他活动委派。修改或取消前核对用户原话、唯一目标、任务版本和指令是否仍有效。 |
| `materials` | 校验控制器注入的执行令牌，向 `read_material` 返回本次任务的快照目录。拒绝过期令牌。 |

后台默认关闭。前台检查用户授权、登记任务、记录结果并决定是否继续操作桌面。当前普通委派可用原生工具、`read_material` 和 `manage`，历史压缩只开放 `read_material`。两个内部工具都要校验执行令牌。接入时请核对[权限说明](privacy.md)，用[后台测试](../../../agent/tests/test_background.py)检查会话隔离、取消和交付。

## 验证改动

[安装完成](start.md)后，用 `make check` 检查控制器代码和格式。在 Mac 运行 `make test` 可以覆盖原生离屏联调。只改一个模块时也能先跑对应的测试文件。

```bash
.venv/bin/python -m pytest -q agent/tests/test_compaction.py
```

[贡献指南](../../../CONTRIBUTING_ZH.md)说明怎样脱敏、提供验证结果和提交 PR。较大的改动请先看[路线图](../../../ROADMAP.md)。

## 维护文档

网站内容来自中英文 README 和 `docs/guide/` 下的对应指南。修改项目概览、标语或首页示例时，请直接编辑两份 README。使用 Node 22.13 或更高版本运行 `make docs`，再用 `npm --prefix github-pages run preview` 本地预览。详见[站点说明](../../../github-pages/README.md)和[工程文档](../../../docs/index.md)。

[跟踪提示词](prompts.md) · [复现示例](examples.md) · [核对实测数据](results.md)
