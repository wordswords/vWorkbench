#!/usr/bin/env bash
# Install Aider and the Python Playwright package; browser builds are separate.
set -euo pipefail

bin_dir="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
# shellcheck source=bin/python-env-common.sh
source "$bin_dir/python-env-common.sh"
"$bin_dir/install-uv.sh"
vwb_install_tool aider-chat aider
