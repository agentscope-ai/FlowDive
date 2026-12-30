#!/usr/bin/env bash
# Create and open a new, local-only Word document, then check the saved file itself.
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
: "${DASHSCOPE_API_KEY:?Set DASHSCOPE_API_KEY for the paid Word test}"
base="${FLOWDIVE_RECORDINGS_DIR:-$HOME/Movies/FlowDive}/word"
mkdir -p "$base"
run=$(mktemp -d "$base/test.XXXXXXXX")
export FLOWDIVE_TEST_WORD_DOC="$run/FlowDive-Quotes-${run##*.}.docx"
echo "New document: $FLOWDIVE_TEST_WORD_DOC"
uv run --script scripts/word/document.py new "$FLOWDIVE_TEST_WORD_DOC"
open -b com.microsoft.Word "$FLOWDIVE_TEST_WORD_DOC"
scripts/quotes/native.sh --word
uv run --script scripts/word/document.py verify "$FLOWDIVE_TEST_WORD_DOC"
