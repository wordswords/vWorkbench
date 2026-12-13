#!/usr/bin/env bash
# Install Zai's modules for Vim's embedded Python, not the shell's Python.
set -euo pipefail

bin_dir="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
# shellcheck source=bin/python-env-common.sh
source "$bin_dir/python-env-common.sh"

probe="$(mktemp)"
trap 'rm -f -- "$probe"' EXIT
if ! VWB_VIM_PYTHON_PROBE="$probe" vim -Nu NONE -i NONE -n -es \
    -c 'py3 import os, sys; open(os.environ["VWB_VIM_PYTHON_PROBE"], "w").write(sys.executable + "\n" + sys.implementation.cache_tag + "\n")' \
    -c 'qa!' || [[ ! -s "$probe" ]]; then
    echo 'Zai requires Vim with working +python3 support.' >&2
    exit 1
fi
mapfile -t vim_python < "$probe"
if [[ "${vim_python[1]:-}" != cpython-* || ! -x "${vim_python[0]:-}" ||
      "$("${vim_python[0]}" -I -c 'import sys; print(sys.implementation.cache_tag)')" != "${vim_python[1]}" ]]; then
    echo "Could not find the interpreter matching Vim's embedded Python." >&2
    exit 1
fi

"$bin_dir/install-uv.sh"
vwb_venv_sync "vim-${vim_python[1]}" "$VWB_PYTHON_ROOT/venvs/vim-${vim_python[1]}" "${vim_python[0]}"
