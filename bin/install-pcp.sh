#!/usr/bin/env bash

# Fail closed until this installer's full dependency set is locked.
exec python3 "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/deploy-lock.py" block bin/install-pcp.sh
set -euo pipefail
IFS=$'\n\t'

sudo dnf install -y pcp pcp-conf pcp-doc pcp-gui
sudo systemctl enable pmcd.service
sudo systemctl start pmcd.service
