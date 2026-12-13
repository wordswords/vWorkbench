#!/usr/bin/env bash

# Fail closed until this installer's full dependency set is locked.
exec python3 "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/deploy-lock.py" block bin/wsl2-firefox.sh
set -euo pipefail
IFS=$'\n\t'

# deal with the horribleness that is Firefox under WSL2

sudo dnf remove -y firefox firefox-esr 2>/dev/null || true

sudo dnf install -y firefox

