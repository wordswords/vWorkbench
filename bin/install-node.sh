#!/usr/bin/env bash

# Fail closed until this installer's full dependency set is locked.
exec python3 "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/deploy-lock.py" block bin/install-node.sh
set -euo pipefail
IFS=$'\n\t'

# Install node via Nodesource.
# NODE_MAJOR can be overridden via the environment to target a different branch.
readonly NODE_MAJOR="${NODE_MAJOR:-22}"

curl -fsSL "https://rpm.nodesource.com/setup_${NODE_MAJOR}.x" | sudo bash -
sudo dnf install -y nodejs
