#!/usr/bin/env bash

# Fail closed until this installer's full dependency set is locked.
exec python3 "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/deploy-lock.py" block bin/enable-debian-unattended-upgrades.sh
set -euo pipefail
IFS=$'\n\t'

# Enables automatic package updates on AlmaLinux by installing `dnf-automatic`
# and starting its timer.

sudo dnf install -y dnf-automatic
sudo systemctl enable --now dnf-automatic.timer
