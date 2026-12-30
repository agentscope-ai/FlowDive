# 如何更新和回退

把模型、运行环境和 FlowDive wheel 看成三个独立版本。每次只更新其中一项，保留上一套路径和验证记录。现有推理服务不需要安装完整的 FlowDive 仓库，部署时只需要脚本、wheel、检查程序、环境和本地模型快照。

## 发布前

在 `server/` 执行 `.venv/bin/python -m pytest tests/test_lifecycle.py tests/test_protocol.py -q`。离线用例覆盖入口检查、重复启动、停服回收、客户端断流、取消失败及其他范围的清理。实际引擎的取消和视觉缓存移交仍需在候选 GPU 实例复验。

| 内容 | 版本依据 | 改动后必查 |
|---|---|---|
| FlowDive 插件 | [pyproject.toml](../pyproject.toml) 的 version，源代码版本和 wheel SHA-256 | HTTP 协议、权限、取消、图片替换、视觉特征移交、实际 KV 命中 |
| vLLM 及 CUDA | [依赖快照](../requirements-h20.txt) 中的 wheel commit、文件摘要和依赖版本，[plugin.py](../flowdive_vllm/plugin.py) 的 VLLM_BASE | 入口加载、内部 Python 接口、GPU Worker、显存、上下文上限、块大小 |
| Qwen4 模型 | 不可变快照路径、供应方版本或文件摘要、处理器、tokenizer、聊天模板 | 图片占位范围、结束标记、非思考模式、图文响应、预读与正式输入前缀 |

线上不执行 `pip install -U vllm`，也无需手动覆盖 vLLM 的 site-packages。保留旧版本的环境、插件、启动脚本及模型。不能把旧缓存跨版本带入新引擎。

## 只更新 FlowDive

1. 在开发机的 `server/` 修改源码和测试，提高 pyproject.toml 中的版本。按 [构建步骤](../README.md) 跑本地测试，生成一个新的 wheel。只上传这次的 wheel、`install.sh`、`serve.sh` 和 `smoke.py` 到新版本目录。对比两端 SHA-256。
2. 在 Linux 保持 `FD_ENV` 和 `MODEL_PATH` 指向旧的已验证版本。选择新的绝对路径作为 `FD_RELEASE`。安装不会改动旧目录，重复使用已存在的目标会退出。安装失败时检查首条报错，修复后换新目录重试。
3. 如果有另一张空闲卡，换 GPU 和端口启动候选。只有一张卡时先安排停机，由 Mac 暂停发送观察和动作请求，排空或取消旧流，只停止自己启动的实例，确认 GPU 和端口已经释放。
4. 在候选端口完成下方验收，再让 Mac 连接新端口。重新建立 scope，重发获准的历史和图片，按需做 `history_end`。旧端口上的 SSE 迟到后不能执行。
5. 记录验证时间、硬件、命令中的非敏感参数、版本、文件摘要和实测数据。确认新实例正常后再停止旧实例。原有发布目录继续保留以便退回。

下面的 `0.1.1` 是假设的候选版本。启动前还需要设置 `FD_ENV`、`MODEL_PATH`、`FD_ROOT` 和 `VLLM_API_KEY`。

```bash
# Example candidate version. Use the exact filename and a fresh release directory.
export FD_RELEASE="$FD_ROOT/releases/0.1.1-01"
export GPU=4 PORT=18844
sha256sum dist/flowdive_vllm-0.1.1-py3-none-any.whl
./install.sh dist/flowdive_vllm-0.1.1-py3-none-any.whl
./serve.sh >"$FD_RELEASE/serve.log" 2>&1 &
candidate_pid=$!
```

## 升级 vLLM 或模型

- 用新的 Python 3.12 环境验证候选 wheel 的来源、摘要、CUDA 兼容性和 `pip check`。先用 `FD_BASELINE=1` 跑原生请求，区分驱动、权重和 FlowDive 引起的问题。
- 修改 `VLLM_BASE` 和依赖快照，重新构建插件。版本检查拒绝未适配的 vLLM。版本号相同的不同构建还须在安装前核对 wheel 摘要。
- 逐个核对 `EndpointPlugin.attach_router/init_state/start/stop`、`state.openai_serving_chat`、`render_chat_request`、`EngineClient.generate/abort/collective_rpc` 和聊天内部请求 ID。核对 `MultiModalKwargsItem` 的序列化、Worker 的 `model_state.encoder_runner`、`prepare_mm_inputs` 和缓存所有权。只有 vLLM 调度器已安排该图时才能把暂存特征交给它。没有匹配时继续走原始编码路径。
- 如果改了模型或模板，检查 `vision_end_token_id` 和多模态占位范围。用相同的完整历史构造短图、跨块图、旧图历史和换图四种输入，逐项核对预读前缀和正式请求的 token、图像标识和占位位置。实际 KV 命中只能证明命中的完整块匹配，不能证明剩余 token 完全相等。模板不能正确定位时停用精确预读。更换模型名时同步更新 `serve.sh`、`state.py`、`plugin.py` 和 `smoke.py`。
- 如果将来必须打源码补丁，先保存上游 commit、原始文件 SHA-256 和补丁，再在全新环境执行 `git apply --check`、应用补丁并构建专用 wheel。首版没有此步骤。优先使用上游新增的稳定接口移除现有 Worker 钩子。

## 候选验收

以下命令在对应服务启动完成后执行。基线与候选请使用相同权重、显存比例和上下文上限。

```bash
"$FD_ENV/bin/python" smoke.py native
"$FD_ENV/bin/python" smoke.py align
"$FD_ENV/bin/python" smoke.py all
grep 'FlowDive reused preencoded vision features' "$FD_RELEASE/serve.log"
"$FD_ENV/bin/python" smoke.py compare
"$FD_ENV/bin/python" smoke.py prefix
"$FD_ENV/bin/python" smoke.py changing
"$FD_ENV/bin/python" smoke.py window
```

- 原生模式跑 native 和 align。align 用合成图调用本地 `/tokenize`，比对历史和当前图像前缀的每个 token。插件模式下 all 验证三种观察模式、颜色、长前缀命中、换图、冲突、跨范围引用、错误凭据、流式取消、重复请求和撤权。
- compare 每组预热一次，再轮换顺序各测六次，输出正式请求到首段文字及前置准备耗时的中位数。比较前确认没有抢占和其他请求。长窗口回归 window 只在模型窗口至少为 1,000,000 时单独运行。
- 在独立测试实例里分别设置 `FD_PREFIX_MATCH_UNIT=auto` 和 `64`。用 prefix 核对同图命中和换图边界，changing 记录连续换图时历史预读的成本。回退时恢复上次的匹配粒度并重启。详见 [实验记录](prefix.md)。
- 如果新版本块大小不再是 2,112，先重新测量边界，更新合成历史长度和换图断言。换图时，截图之前对齐的纯文本块仍可能命中。不能直接删除命中断言。功能错误、图像串用、取消失败、引擎报错或性能明显回退时停止切换。

## 回退

先阻止旧请求在 Mac 派发动作。只有在确认是本次启动的候选进程时才向它发送 SIGTERM，等 GPU 释放后再重启。不可按进程名批量停止。

- **回到上一版插件**。切回上次记录的启动脚本、`FD_ENV`、`FD_RELEASE` 和 `MODEL_PATH`，恢复原来的端口和参数。执行 `./serve.sh` 后重跑 all。
- **临时停用插件**。使用同一已验证环境执行 `FD_BASELINE=1 ./serve.sh`，再跑 native。原生模式只供独立客户端对照。需要[专用请求头、观察和撤权接口](api.md)的实验客户端不会自动切到原生模式。恢复联调前先重新启用插件。
- **重新启用**。卸下临时开关，选择验证通过的不可变发布目录重启。两种模式都需要重建会话输入，不能假定 KV 仍驻留。
