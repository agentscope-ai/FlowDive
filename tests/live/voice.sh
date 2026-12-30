#!/bin/bash
# Opt in explicitly. Only synthesized audio and generated images are sent to real services.
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${DASHSCOPE_API_KEY:?Set DASHSCOPE_API_KEY}"
export FLOWDIVE_PYTHON="${FLOWDIVE_PYTHON:-$(command -v python)}"
export FLOWDIVE_LANGUAGE=zh PYTHONPATH="$PWD/agent/src"
tmp="$(mktemp -d)"
trap 'python -c "import shutil, sys; shutil.rmtree(sys.argv[1])" "$tmp"' EXIT
export FLOWDIVE_LOG_DIR="$tmp/logs"
sources=(macos/FlowDive/FlowLog.swift macos/FlowDive/Desktop/Open.swift macos/FlowDive/Speech/*.swift macos/FlowDive/Agent/{Message,AgentProcess,SessionSocket}.swift tests/live/VoiceFixture.swift)
compile_fixture() {
    swiftc -target "$(uname -m)-apple-macos14" -parse-as-library "${sources[@]}" "tests/live/$1.swift" -o "$tmp/$1"
}
if [[ ${1:-} == vad ]]; then
    export FLOWDIVE_LOG_LEVEL=debug
    compile_fixture VoiceVAD
    "$tmp/VoiceVAD" | tee "$tmp/trials.tsv"
    python - "$tmp" <<'REPORT'
import csv, json, statistics, sys
from pathlib import Path

root = Path(sys.argv[1])
events = [json.loads(line) for line in (root / "logs/mac.jsonl").read_text().splitlines()]
ready = {e["stream"]: e for e in events if e["event"] == "speech.ready"}
forced = {e["stream"] for e in events if e["event"] == "asr.finish_requested"}
with (root / "trials.tsv").open() as f:
    trials = list(csv.DictReader(f, delimiter="\t"))
for ms in (400, 700):
    rows = [r for r in trials if int(r["ms"]) == ms]
    for r in rows:
        ack = ready[r["stream"]]
        if ack.get("server_silence_ms") != ms or ack.get("server_threshold") != 0.4:
            raise SystemExit("Unexpected server VAD configuration")
    short = [int(r["last_final_ms"]) for r in rows if r["case"] in ("open", "pause", "volume", "idle")
             and r["exact"] == "true" and int(r["last_final_ms"]) >= 0]
    exact = sum(r["exact"] == "true" for r in rows)
    print(f"{ms} ms: exact {exact}/{len(rows)}, short median {statistics.median(short) if short else 'n/a'} ms",
          f"(n={len(short)}), forced {sum(r['stream'] in forced for r in rows)}")
    for name in ("gap250", "gap500", "gap600", "two"):
        cases = [r for r in rows if r["case"] == name]
        print(f"  {name}: {sum(int(r['finals']) > 1 for r in cases)}/{len(cases)} split")
if any(r["starts"] != r["finals"] or int(r["drafts"]) or not int(r["finals"]) for r in trials):
    raise SystemExit("Missing or unconfirmed ASR results")
REPORT
    exit 0
fi
verify_prefill() {
    python - "$FLOWDIVE_LOG_DIR" "$1" <<'REPORT'
import json, sys
from pathlib import Path

root = Path(sys.argv[1])
events = [json.loads(line) for line in (root / "agent.jsonl").read_text().splitlines()]
expected = {e["turn"] for e in events if e["event"] == "voice.pause"}
begun = set()
previews = set()
for e in events:
    turn = e.get("turn")
    if e["event"]=="turn.receive" and e["kind"]=="start":
        begun.add(turn)
    if e["event"]=="prefill.preview.start":
        previews.add(turn)
    if e["event"]=="http.chat.start" and turn not in begun:
        raise SystemExit("Model request before final transcript")
if not expected or not expected <= previews:
    raise SystemExit(f"Local previews started for {len(previews & expected)}/{len(expected)} turns")
usage = [e for e in events if e["event"] == "inference.usage" and e["turn"] in expected]
hits = sum(bool(e.get("cached_tokens")) for e in usage)
print(f"Local previews for {len(expected)} turns, KV hits on {hits}/{len(usage)} finished requests")
if sys.argv[2] == "continuation":
    mac = [json.loads(line) for line in (root / "mac.jsonl").read_text().splitlines()]
    streams = {e["stream"] for e in mac if e["event"] == "asr.start"}
    ready = {e["stream"] for e in mac if e["event"] == "speech.ready"
             and e.get("server_silence_ms") == 400 and e.get("server_threshold") == 0.4}
    if not streams or streams != ready:
        raise SystemExit("Missing or unexpected server VAD configuration")
    if any(sum(e["event"] == kind for e in mac) != len(expected) for kind in ("asr.vad_start", "asr.final")):
        raise SystemExit("Mismatch between speech starts, transcripts and previews")
REPORT
}
if [[ ${1:-} == continuation ]]; then
    export FLOWDIVE_LOG_LEVEL=debug
    compile_fixture VoiceContinuation
    result=0
    "$tmp/VoiceContinuation" || result=$?
    if [[ $result == 0 || -f "$FLOWDIVE_LOG_DIR/agent.jsonl" ]]; then
        verify_prefill continuation
    fi
    exit "$result"
fi
if [[ ${1:-} == --activate-qq-music ]]; then
    compile_fixture VoiceCommand
    "$tmp/VoiceCommand" --activate-qq-music
    exit 0
fi
compile_fixture VoiceLoop
"$tmp/VoiceLoop"
if [[ ${1:-} == all ]]; then
    export FLOWDIVE_LOG_LEVEL=debug
    compile_fixture VoiceCommand
    "$tmp/VoiceCommand"
    "$tmp/VoiceCommand" --delay-vad
    verify_prefill all
    compile_fixture VoiceRecovery
    "$tmp/VoiceRecovery"
fi
