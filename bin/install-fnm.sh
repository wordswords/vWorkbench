#!/usr/bin/env bash

# Fail closed until this installer's full dependency set is locked.
exec python3 "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/deploy-lock.py" block bin/install-fnm.sh
set -euo pipefail
IFS=$'\n\t'

# Install fnm
curl -fsSL https://fnm.vercel.app/install | bash

