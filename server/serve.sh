#!/usr/bin/env bash
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
: "${MODEL_PATH:?Set MODEL_PATH to the trusted local Qwen4 snapshot}"
: "${GPU:?Select an idle H20 by index}"
port=${PORT:-18843}
envdir=${FD_ENV:-"$here/.venv"}
run=${FD_ROOT:-"$here/.run"}
mkdir -p "$run"
cd "$run"
[[ "$GPU" =~ ^[0-9]+$ && "$port" =~ ^[0-9]+$ && -f "$MODEL_PATH/config.json" ]]
: "${VLLM_API_KEY:?Supply a private bearer token via the environment}"
export VLLM_API_KEY
if ss -H -lnt "sport = :$port" | grep -q .; then echo "Port in use" >&2; exit 1; fi
used=$(nvidia-smi -i "$GPU" --query-gpu=memory.used --format=csv,noheader,nounits)
if [[ ! "$used" =~ ^[0-9]+$ ]] || (( used > 64 )); then echo "GPU $GPU unavailable ($used MiB)" >&2; exit 1; fi
export CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES="$GPU"
export CUDA_HOME="$envdir/lib/python3.12/site-packages/nvidia/cu13"
mkdir -p cuda-link
ln -sfn "$CUDA_HOME/lib/libcudart.so.13" cuda-link/libcudart.so
export LIBRARY_PATH="$PWD/cuda-link:$CUDA_HOME/lib${CUDA_COMPAT:+:$CUDA_COMPAT}"
export LD_LIBRARY_PATH="${CUDA_COMPAT:+$CUDA_COMPAT:}$CUDA_HOME/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PATH="$envdir/bin:$CUDA_HOME/bin:$PATH"
export XDG_CACHE_HOME="$PWD/cache" HF_HOME="$PWD/cache/hf" HF_HUB_OFFLINE=1
export VLLM_NO_USAGE_STATS=1 VLLM_USE_RUST_FRONTEND=0 OMP_NUM_THREADS=8 PYTHONDONTWRITEBYTECODE=1
# Keep raw prompts and responses out of vLLM's native logs at every trace level.
export FLOWDIVE_LOG_LEVEL="${FLOWDIVE_LOG_LEVEL:-debug}" FLOWDIVE_LOG_DIR="${FLOWDIVE_LOG_DIR:-$PWD/logs}"
export VLLM_LOGGING_LEVEL=INFO VLLM_DEBUG_LOG_API_SERVER_RESPONSE=false VLLM_SERVER_DEV_MODE=0
args=(--no-enable-log-requests --disable-uvicorn-access-log)
if [[ "$FLOWDIVE_LOG_LEVEL" == off ]]; then
    export VLLM_LOGGING_LEVEL=WARNING
    args+=(--disable-log-stats)
fi
case ${FD_PREFIX_MATCH_UNIT:-auto} in
    auto) ;;
    64) args+=(--prefix-match-unit 64) ;;
    *) echo "FD_PREFIX_MATCH_UNIT must be auto or 64" >&2; exit 2 ;;
esac
if [[ ${FD_BASELINE:-0} == 1 ]]; then
    export VLLM_PLUGINS=""
else
    export VLLM_PLUGINS=flowdive
    : "${FD_RELEASE:?Set FD_RELEASE to the verified release directory}"
    export PYTHONPATH="$FD_RELEASE/site"
    "$envdir/bin/python" -c 'from flowdive_vllm.plugin import check_version; check_version()'
    if [[ -n ${FD_BENCH_TRACE:-} ]]; then
        [[ "$FD_BENCH_TRACE" = /* && -f "$FD_BENCH_TRACE" && -w "$FD_BENCH_TRACE" ]]
        export VLLM_PLUGINS=flowdive,flowdive_timing
        "$envdir/bin/python" -c 'import fd_timing'
        args+=(--worker-extension-cls fd_timing.TimingWorker)
    else
        args+=(--worker-extension-cls flowdive_vllm.worker.VisionWorker)
    fi
fi
exec "$envdir/bin/vllm" serve "$MODEL_PATH" --host 127.0.0.1 --port "$port" \
    --served-model-name Qwen4-35B-A3B-FP8 --trust-remote-code \
    --max-model-len "${MAX_MODEL_LEN:-1000000}" --max-num-seqs 4 --gpu-memory-utilization 0.82 \
    --enable-prefix-caching --enable-prompt-tokens-details --kv-cache-dtype nvfp4 \
    --attention-config.indexer_kv_dtype fp8 --reasoning-parser qwen4 \
    --disable-flashinfer-autotune "${args[@]}"
