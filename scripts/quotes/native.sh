#!/usr/bin/env bash
# Compile the production Mac components with a window-scoped test entry point.
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
if [[ "${1:-}" == --word ]]; then
    out=$(dirname "${FLOWDIVE_TEST_WORD_DOC:?Run scripts/word/record.sh}")
else
    unset FLOWDIVE_TEST_WORD_DOC
    base="${FLOWDIVE_RECORDINGS_DIR:-$HOME/Movies/FlowDive}/quotes"
    mkdir -p "$base"
    out=$(mktemp -d "$base/native.XXXXXXXX")
fi
echo "Run directory: $out"
export FLOWDIVE_HOME="$out/home" FLOWDIVE_LOG_DIR="$out/logs" FLOWDIVE_LANGUAGE=zh
export PYTHONPATH="$PWD/agent/src${PYTHONPATH:+:$PYTHONPATH}"
export FLOWDIVE_PYTHON=$("${PYTHON:-.venv/bin/python}" -c 'import sys; print(sys.executable)')
export FLOWDIVE_LOG_LEVEL=info
if [[ "${1:-}" != --smoke ]]; then
    : "${DASHSCOPE_API_KEY:?Set DASHSCOPE_API_KEY to run the live model test}"
fi
swiftc -target "$(uname -m)-apple-macosx15.0" -parse-as-library \
  macos/FlowDive/FlowLog.swift macos/FlowDive/{Agent,Views,Desktop,Speech}/*.swift \
  scripts/word/Word.swift scripts/quotes/Native.swift -o "$out/record"
"$out/record" "$out" "$@" 2>&1 | tee "$out/run.log"
