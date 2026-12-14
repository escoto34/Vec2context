#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
unset VIRTUAL_ENV UV_PROJECT_ENVIRONMENT
args=()
case "${1:-}" in
 dense) args=(--extra dense) ;;
 "") ;;
 *) echo "usage: $0 [dense]" >&2; exit 2 ;;
esac
new=false
[[ -e .venv ]] || new=true
uv sync --locked --no-dev "${args[@]}"
if $new; then touch .venv/.vec2context-install; fi
VEC_HOME="$(mktemp -d)"
trap 'rm -rf -- "$VEC_HOME"' EXIT
export VEC_HOME
.venv/bin/vec2context memory_stats
printf 'Executable %s/.venv/bin/vec2context\n' "$PWD"
