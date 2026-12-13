#!/usr/bin/env bash
# Set up Oh My Zsh and its plugins without running upstream installers.
set -euo pipefail
root="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
exec python3 "$root/bin/deploy-lock.py" git-group zsh
