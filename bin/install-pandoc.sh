#!/usr/bin/env bash

# Fail closed until this installer's full dependency set is locked.
exec python3 "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/deploy-lock.py" block bin/install-pandoc.sh
set -euo pipefail
IFS=$'\n\t'

sudo dnf install -y pandoc texlive-scheme-basic texlive-xetex librsvg2

