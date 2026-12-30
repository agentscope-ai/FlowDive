#!/usr/bin/env bash
# Publish only a verified recording from the window-scoped native test.
set -euo pipefail
cd "$(dirname "$0")/../.."
run=${1:?Supply the native trial directory}
target=${2:-"$run/export"}
grep -qx PASS "$run/run.log"
if [[ -f "$run/audit.json" ]]; then
name=quotes
"${PYTHON:-.venv/bin/python}" - "$run/audit.json" <<'PY'
import json
import sys
from pathlib import Path
audit = json.loads(Path(sys.argv[1]).read_text())
if (audit.get("saved") != ["12", "青竹", "540"] or audit.get("edited") is not False
        or [audit.get(k) for k in ["opens", "saves", "submits"]] != [1, 1, 0]):
    raise SystemExit("Refusing to export an unverified draft")
PY
else
    name=word
    uv run --script scripts/word/document.py verify "$run"/FlowDive-Quotes-*.docx
fi
mkdir -p "$target"
movie="$target/$name.mp4"
ffmpeg -v error -y -i "$run/native.mp4" -map 0:v:0 -an -map_metadata -1 -vf fps=24 \
  -c:v libx264 -preset medium -pix_fmt yuv420p -crf 18 -movflags +faststart "$movie"
ffmpeg -v error -y -ss 6 -i "$movie" -frames:v 1 -vf scale=1280:-2 "$target/$name.png"
ffmpeg -v error -y -i "$movie" -filter_complex \
  'setpts=PTS/3,fps=8,scale=960:-2:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle' \
  -loop 0 "$target/$name.gif"
ffprobe -v error -show_entries stream=codec_name,width,height:format=duration,size "$movie"
