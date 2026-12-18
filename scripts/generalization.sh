#!/usr/bin/env bash
# Run from the repository root with the locked dense and events extras.
set -euo pipefail
umask 077
: "${VEC_E5_DIR:?Set the path to an existing local E5 directory}"
: "${1:?Pass the path to an existing LongMemEval oracle JSON}"
export PATH="$PWD/.venv/bin:$PATH"
D=$(mktemp -d)
echo "Private results directory $D"
export VEC_HOME="$D/vault" VEC_PROJECT=controlled-audit
python -m benchmarks.run "$1" >"$D/oracle"
unset VEC_E5_DIR VEC_FS_EVENTS VEC_LARGE_CACHE
python -m benchmarks.run >"$D/run"
python -m benchmarks.scale --notes 5000 --samples 40 >"$D/scale"
VEC_FS_EVENTS=1 python -m benchmarks.scale --notes 5000 --samples 40 >"$D/events"
VEC_FS_EVENTS=1 VEC_LARGE_CACHE=1 python -m benchmarks.scale --notes 5000 --samples 40 >"$D/watch"
python -m benchmarks.progressive_eval >"$D/finalprog"
python -m benchmarks.generalization_controls >"$D/graph"
python -m benchmarks.generalization_controls --tools >"$D/tools"
python -m benchmarks.generalization >"$D/trials"
nvidia-smi --query-gpu=memory.used,power.draw --format=csv,noheader,nounits -l 1 >"$D/gpu" &
monitor=$!
trap 'kill "$monitor" 2>/dev/null || true' EXIT
python -m benchmarks.adaptive_eval --model gemma4:e4b --arm lab_host --output "$D/gemma.json"
kill "$monitor"
trap - EXIT
python -m benchmarks.generalization --multi >"$D/multi"
python -m benchmarks.generalization_report "$D" >"$D/audit-generalization.json"
