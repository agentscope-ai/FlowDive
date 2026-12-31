# 运行第一个任务

**先用文字试一次，只需一把百炼 API Key。** 准备 macOS 14+、Git、Python 3.12 和带 Swift 5.10+ 的 Xcode 命令行工具。不需要 GPU，也不用打开麦克风或后台权限。

## 1. 安装

```bash
git clone https://github.com/agentscope-ai/FlowDive.git
cd FlowDive
python3.12 -m venv .venv
make setup
```

安装依赖时需要联网。可以用 `swift --version` 和 `python3.12 --version` 检查环境。Makefile 会自动使用项目的 `.venv`，无需手动激活。

## 2. 填写 .env

```bash
cp -n .env.example .env
open -e .env
```

在 `export FLOWDIVE_API_KEY=` 的等号后粘贴百炼密钥，保存并关闭文件。[示例](../../../.env.example)里的 `FLOWDIVE_BASE_URL` 已指向百炼，`FLOWDIVE_MODEL` 默认为 `deepseek-v4.1-flash-1214`。已有的 `.env` 会保留。

## 3. 启动

```bash
source .env && make app
```

菜单栏出现飞鸟图标后，保持终端运行。打开「文本编辑」新建空白文稿，把私人窗口移出要共享的屏幕。点击飞鸟开始会话，选择一块屏幕，按提示授予录屏和辅助功能权限。

**试一句“指出文件菜单的位置”。** 点击浮条中间输入这句话，看看菜单旁是否出现一个短暂的圆圈。按 **Esc** 可停止前台操作，试完在显示器菜单关闭共享。

共享后，FlowDive 能自动点击和输入。截图、指令和相关历史会发给所选模型服务，调用可能收费。[查看数据与权限](privacy.md)

下次启动时，在项目目录里重复第 3 步即可。若只想检查安装，可以在第 1 步完成后运行 `make check` 和 `make test`，两者都不需要付费模型。单独运行 `make build` 会生成 `macos/.build/FlowDive.app`。

## 模型配置

使用默认模型只需填写密钥。换模型、使用本地语音或启用后台任务，请看[模型与可选功能](settings.md)。

## 常见问题

| 现象 | 先检查什么 |
| --- | --- |
| 菜单栏应用无法启动本地服务 | 在仓库根目录执行 `make setup`，再用 `make app` 启动。 |
| 无法选择屏幕 | 为当前版本的应用授权屏幕录制，重启后重新选屏。 |
| 无法点击或输入 | 核对辅助功能授权范围，确认焦点在目标文档内。 |
| 模型报错 | 检查当前终端是否已加载密钥，账号能否调用所选模型。修改 `.env` 后需要重启。 |

反馈问题时请说明出错步骤和错误码，去掉密钥、截图和原始日志。[查看本地记录说明](privacy.md#本地记录)。
