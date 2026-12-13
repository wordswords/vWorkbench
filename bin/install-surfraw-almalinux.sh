#!/usr/bin/env bash

# Fail closed until this installer's full dependency set is locked.
exec python3 "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/deploy-lock.py" block bin/install-surfraw-almalinux.sh
set -euo pipefail
IFS=$'\n\t'

readonly CLONE_DIR="/tmp/surfraw"
sudo dnf install git make perl
sudo rm -rf "${CLONE_DIR}"
git clone https://gitlab.com/surfraw/Surfraw.git "${CLONE_DIR}"
cd "${CLONE_DIR}"
./prebuild
make
sudo make install
cd -
