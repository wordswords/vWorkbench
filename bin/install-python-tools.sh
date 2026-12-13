#!/usr/bin/env bash
set -euo pipefail

bin_dir="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
# shellcheck source=bin/python-env-common.sh
source "$bin_dir/python-env-common.sh"
"$bin_dir/install-uv.sh"

vwb_install_tool asciinema asciinema
vwb_install_tool shell-gpt sgpt
vwb_install_tool vim-vint vint
vwb_install_tool epy-reader epy
