#!/usr/bin/env bash
# Install only the uv release in the workbench lock, isolated from other uv installs.
set -euo pipefail

bin_dir="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
version="$(python3 "$bin_dir/deploy-lock.py" version uv)"
target="$HOME/.local/share/vworkbench/uv/$version"
matches_locked_uv() {
    local name actual
    [[ -x "$1" ]] || return 1
    read -r name actual _ <<< "$("$1" --version)"
    [[ "$name" == uv && "$actual" == "$version" ]]
}
if matches_locked_uv "$target/uv"; then
    exit 0
fi

[[ $(uname -sm) == 'Linux x86_64' ]] || { echo 'uv is locked for Linux x86-64 only.' >&2; exit 1; }
mkdir -p -- "$(dirname -- "$target")"
temp="$(mktemp -d -- "$(dirname -- "$target")/.install.XXXXXXXX")"
trap 'rm -rf -- "$temp"' EXIT
python3 "$bin_dir/deploy-lock.py" fetch-artifact uv "$temp/uv.tgz"
mkdir -- "$temp/bin"
tar -xzf "$temp/uv.tgz" --strip-components=1 -C "$temp/bin"
matches_locked_uv "$temp/bin/uv"
mv -nT -- "$temp/bin" "$target"
matches_locked_uv "$target/uv"
