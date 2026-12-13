#!/usr/bin/env bash
set -euo pipefail
bin_dir="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
exec "$bin_dir/install-locked-release.sh" delta
