#!/usr/bin/env bash
# Run in a checkout with dense, events and catboost installed. Keep model traces private.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
export PATH="$PWD/.venv/bin:$PATH" OPENBLAS_NUM_THREADS=1
group=${1:-all}
case "$group" in all|models|replays|offline) ;; *) echo 'Expected all, models, replays or offline' >&2; exit 2 ;; esac
mkdir -p .bench-work
work=$(mktemp -d "$PWD/.bench-work/run.XXXXXXXX")
echo "Private results in $work"
for key in "${!VEC_@}"; do unset "$key"; done
export VEC_HOME="$work/vault" VEC_PROJECT=benchmark
if [[ $group == all || $group == offline ]]; then
    python -m benchmarks.fetch oracle "$work/assets"
    python -m benchmarks.fetch e5 "$work/assets"
    mkdir "$work/ref"
    git archive d055f97 vec2context | tar -x -C "$work/ref"
    ln -s "$work/ref/vec2context" "$work/reference_vec"
    python -m benchmarks.lab_recheck --e5 "$work/assets" > "$work/lab.json"
    python -m benchmarks.offline_matrix "$work/assets" "$work/ref" "$work/offline"
    python -m benchmarks.coding_lab retrieval > "$work/coding.json"
    python -m benchmarks.coding_lab risks > "$work/risks.json"
    python -m benchmarks.hidden_repairs --controls > "$work/controls.jsonl"
    python -m benchmarks.hidden_repairs > "$work/hidden.jsonl"
    python -m benchmarks.source_replay > "$work/source.jsonl"
    python -m benchmarks.scale --notes 5000 --samples 40 > "$work/scale"
    VEC_FS_EVENTS=1 python -m benchmarks.scale --notes 5000 --samples 40 > "$work/events"
    VEC_FS_EVENTS=1 VEC_LARGE_CACHE=1 python -m benchmarks.scale --notes 5000 --samples 40 > "$work/watch"
    python -m benchmarks.ablation_api > "$work/api.json"
    python -m benchmarks.ablation_api --long > "$work/long.json"
    python -m benchmarks.ablation "$work/assets" > "$work/ablation.json"
    python -m benchmarks.ablation_holdout "$work/assets/oracle.json" > "$work/holdout.json"
    python -m benchmarks.cutoff_recheck "$work/assets" > "$work/quality.json"
    PYTHONPATH="$work" python -m benchmarks.paired_retrieval "$work/assets/oracle.json" > "$work/paired.json"
fi
if [[ $group == all || $group == models ]]; then
    python -m benchmarks.model_matrix "$work/model-work" > "$work/models.json"
fi
if [[ $group == all || $group == replays ]]; then
    python -m benchmarks.replay_matrix "$work/replays"
fi
python -m benchmarks.collect "$work" --group "$group"
python -m benchmarks.readme_chart
python -m benchmarks.model_charts
python -m benchmarks.report
