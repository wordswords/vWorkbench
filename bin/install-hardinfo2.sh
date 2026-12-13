#!/usr/bin/env bash

# Fail closed until this installer's full dependency set is locked.
exec python3 "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/deploy-lock.py" block bin/install-hardinfo2.sh
set -euo pipefail
IFS=$'\n\t'

readonly HARDINFO_LOG="hardinfo2.log"

sudo dnf install -y epel-release
sudo dnf install -y hardinfo sysbench
hardinfo | tee "${HARDINFO_LOG}"

