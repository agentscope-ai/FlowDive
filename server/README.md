# FlowDive 推理服务

这个目录是可独立构建的 H20 推理实验。Linux 运行一个 vLLM 实例，实验客户端通过 HTTP 和 SSE 调用它。当前 Mac 应用[使用 Responses API](../agent/src/flowdive/components/inference/responses.py)，启动应用无需部署这个插件。会话调度、用户授权、语音、桌面动作和 Codex CLI 都留在 Mac。验证结果见 [H20 实测](docs/h20.md)，接入参数见 [接口说明](docs/api.md)，版本维护见 [更新与回退](docs/upgrade.md)。

| 开发任务 | 阅读和验证 |
| --- | --- |
| 从 Mac 接入 | [请求与返回](docs/api.md) · [模拟协议测试](tests/test_protocol.py) |
| 改插件 | [接口注册](flowdive_vllm/plugin.py) · [生命周期测试](tests/test_lifecycle.py) |
| 验证一台 GPU | [H20 基线](docs/h20.md) · [smoke.py](smoke.py) · [升级和回退](docs/upgrade.md) |
| 复查研究数据 | [课题和测量结果](docs/research.md) · [复现命令](bench/README.md) |

## 本地开发

在 `server/` 执行。使用 Python 3.12 和 uv，Mac 无需 CUDA 或 vLLM。测试用替身验证协议与生命周期，真实 GPU 由下方脚本验证。

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e '.[test]' build setuptools wheel 'ruff==0.13.0'
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
.venv/bin/python -m build --wheel --no-isolation
shasum -a 256 dist/*.whl
```

本地示例固定了用于复现的 Ruff 版本。升级检查工具时，先在干净检出中对照默认规则，再区分本次代码引入的问题。两个[文档示例](docs/api.md)可用 `.venv/bin/python -m pytest -q tests/test_protocol.py -k documented` 单独验证。

## Linux 安装和启动

目标为 Linux x86_64、CPython 3.12、单卡 H20、单 API 进程、单模型 `Qwen4-35B-A3B-FP8`。需要可信的本地模型快照，启动脚本会启用 `--trust-remote-code`。准备好支持进程 CUDA 13.0 的驱动环境，旧驱动的实测组合见 [环境记录](docs/h20.md)。服务器上的模型和环境路径由部署方配置，仓库不存模型、密钥或账户信息。

以下命令都在 Linux 的 `server/` 下执行。`FD_ENV`、`FD_RELEASE`、`FD_ROOT` 和 `MODEL_PATH` 建议使用绝对路径，因为 [serve.sh](serve.sh) 会切换到运行目录。

如已有核对过的 vLLM 环境，直接将 `FD_ENV` 指向它。新建环境时单独执行以下命令。依赖快照仅用于 Linux。

```bash
export FD_ENV="$PWD/.venv"
python3.12 -m venv "$FD_ENV"
"$FD_ENV/bin/python" -m pip install -r requirements-h20.txt
"$FD_ENV/bin/python" -m pip check
```

### 安装插件

把本目录和构建好的 wheel 放到 Linux。示例路径和 GPU 序号按现场替换，先用 `nvidia-smi` 核对空闲卡。

```bash
umask 077
export MODEL_PATH=/path/to/Qwen4-35B-A3B-FP8
export GPU=3 PORT=18843 MAX_MODEL_LEN=1000000
export FD_ROOT="$PWD/.run"
export FD_RELEASE="$FD_ROOT/releases/0.1.0-01"
./install.sh dist/flowdive_vllm-0.1.0-py3-none-any.whl
```

[install.sh](install.sh) 只把插件安装到新目录。省略 wheel 参数会在 Linux 上从本目录构建，需要可用的构建依赖。安装目录必须是新的绝对路径。

### 前台服务

在 Mac 和 Linux 使用同一份 `VLLM_API_KEY`。可由密钥管理器注入，或在两边各执行一次下面的命令，按提示输入相同的令牌。

```bash
export VLLM_API_KEY="$(python3 -c 'import getpass; print(getpass.getpass("VLLM_API_KEY "))')"
```

在 Linux 运行 `./serve.sh`，或回到仓库根目录运行 `make server`。默认只监听 `127.0.0.1:18843`。保持服务运行，在 Mac [建立隧道并选屏](../README_ZH.md)。按 Ctrl+C 停止服务。

### 独立验证

如果只想在 Linux 做一次自测，完成安装与密钥设置后，直接用下面的方式启动。每张卡只起一个实例。先在 `$FD_ROOT/serve.log` 中看到启动完成，再执行测试命令。

```bash
./serve.sh >"$FD_ROOT/serve.log" 2>&1 &
server_pid=$!
# Wait for "Application startup complete" in the log before testing.
"$FD_ENV/bin/python" smoke.py all
# Optional, one large synthetic request followed by a cache-hit check.
"$FD_ENV/bin/python" smoke.py window
kill -TERM "$server_pid"
wait "$server_pid"
```

使用默认诊断级别，在 `${FLOWDIVE_LOG_DIR:-$FD_ROOT/logs}/server.jsonl` 中查找 `vision.reused`，这条日志证明 GPU Worker 实际移交了视觉特征。开关和请求追踪见[诊断日志](../docs/diagnostics.md)。窗口测试单独运行，会持续占用一张 GPU。普通测试只用合成色块，绝不执行模型输出。

## 运行边界

单机单卡，单 API 进程，进程重启后由 Mac 重发获准历史。多机、多 API 副本、并发用户隔离、跨重启 KV 持久化均未实现。当前以正确性和可回退为目标，GPU 的视觉 RPC 与语言推理在同一 Worker 上运行，可能相互排队。Mac 应合并连续帧，只提交新的稳定候选。没有保证每次命中 KV，也没有保证对所有在途图片计算去重。

## 如何接入 vLLM

服务器只通过插件和 Worker 两个入口扩展 vLLM。`flowdive_vllm` 包根没有公开类型。部署脚本从 `flowdive_vllm.plugin` 导入 `check_version`，核对引擎版本和唯一的插件注册。Mac 控制器通过 HTTP 和 SSE 调用服务。

- [pyproject.toml](pyproject.toml) 将 `flowdive_vllm.plugin:FlowDivePlugin` 注册到 `vllm.endpoint_plugins`。启动时显式允许 `flowdive`。正式服务和[独立计时插件](bench/pyproject.toml)分别打包，推理、流式响应和请求取消都由 vLLM 原生路径处理。
- [plugin.py](flowdive_vllm/plugin.py) 负责路由、认证和请求校验。插件只接管带 FlowDive 头的聊天请求，普通客户端和 Responses 沿用原生路由。
- [service.py](flowdive_vllm/service.py) 为每个 API 应用维护独立的服务实例。重复启动只保留一个清理计时器。停止时先拒绝新请求，再撤销活动范围、取消未完成的请求并通知 Worker 释放暂存特征。即使一条请求取消失败，其余范围仍会清理。
- [state.py](flowdive_vllm/state.py) 在单个 API 进程中记录图片、外部请求 ID 和对应的引擎 ID。每个部署只接受一个受信任的 Mac 身份。
- [engine.py](flowdive_vllm/engine.py) 复用原生聊天渲染器。预读时关闭生成头，按最后一张图的占位范围和 `vision_end_token_id` 截断，内部最多生成一个 token 并丢弃。历史预读保留全部轮次。正式请求交给原生聊天处理器。
- [worker.py](flowdive_vllm/worker.py) 经 `--worker-extension-cls flowdive_vllm.worker.VisionWorker` 加载。包根不导入 HTTP 和 GPU 模块，两个入口可独立加载。仅视觉模式把服务内部生成的多模态输入交给同一张 GPU 的视觉编码器。首次使用时在当前 Worker 实例包装 `prepare_mm_inputs`，调度器分配位置后才把匹配的特征移交原生缓存。这个钩子依赖 vLLM 内部实现，升级必须重测。

与 FlashCUA Live 相同，提前编码和预读都服务于下一次正式请求。这里保留 vLLM 的 HTTP 服务和调度器，不引入额外网关、独立模型副本、定制 GPU 内核或对安装目录的源码覆盖。参考 [vLLM EndpointPlugin](https://docs.vllm.ai/en/stable/api/vllm/plugins/endpoint_plugins/interface/)。

## 前缀缓存实验

默认使用 vLLM 自动匹配粒度。仅在单独的测试实例启动时设置 `FD_PREFIX_MATCH_UNIT=64 ./serve.sh` 可启用更细的匹配。切回 `FD_PREFIX_MATCH_UNIT=auto` 后重启即可恢复。两个设置都使用原生物理缓存块。查看 [64 token 对照结果](docs/prefix.md) 和 [相对 FlashCUA 的优化建议](docs/flashcua.md)。
