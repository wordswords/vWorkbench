#!/usr/bin/env bash
set -euo pipefail
IFS=$'\n\t'

bin_dir="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
file="$(mktemp -- "$bin_dir/../.textidote.XXXXXXXX")"
trap 'rm -f -- "$file"' EXIT
python3 "$bin_dir/deploy-lock.py" fetch-artifact texidote "$file"
chmod 700 "$file"
mv -fT -- "$file" "$bin_dir/../textidote.jar"
