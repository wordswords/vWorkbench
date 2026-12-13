#!/usr/bin/env bash
set -euo pipefail

bin_dir="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
# shellcheck source=bin/python-env-common.sh
source "$bin_dir/python-env-common.sh"

aider_bin="$(vwb_runtime_tool aider)"
if [[ ! -x "$aider_bin" ]]; then
    echo 'Aider not found. Run bin/deploy-vibe-coding-tools.sh first.' >&2
    exit 1
fi
exec "$bin_dir/with-vworkbench-secret.sh" deepseek "$aider_bin" \
    --model deepseek/deepseek-chat --architect --editor-edit-format whole "$@"
