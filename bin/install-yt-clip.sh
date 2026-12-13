#!/usr/bin/env bash
# Install the yt-dlp command used by the Fabric video helpers.
set -euo pipefail

bin_dir="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
# shellcheck source=bin/python-env-common.sh
source "$bin_dir/python-env-common.sh"
"$bin_dir/install-uv.sh"
vwb_install_tool yt-dlp yt-dlp
