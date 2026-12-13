#!/usr/bin/env bash

# Fail closed until this installer's full dependency set is locked.
exec python3 "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/deploy-lock.py" block bin/update-all-packages-locally.sh
set -euo pipefail
IFS=$'\n\t'

# `dnf update` and `dnf upgrade` are aliases for the same operation; run one.
sudo dnf upgrade -y --allowerasing --skip-broken --nobest -q
