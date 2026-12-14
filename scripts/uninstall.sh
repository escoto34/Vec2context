#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -L .venv || ! -f .venv/.vec2context-install ]]; then
 echo 'Refusing to remove an environment not created by install.sh' >&2
 exit 1
fi
rm -rf -- .venv
echo 'Private data and client settings preserved.'
