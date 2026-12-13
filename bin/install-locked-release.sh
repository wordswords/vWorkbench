#!/usr/bin/env bash
# Install self-contained, hash-locked Linux x86-64 release artifacts.
set -euo pipefail

bin_dir="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
lock="$bin_dir/deploy-lock.py"
root="$HOME/.local/share/vworkbench"
[[ $(uname -sm) == 'Linux x86_64' ]] || { echo 'Released artifacts are locked for Linux x86-64 only.' >&2; exit 1; }
name="${1:?supply a release name}"
case "$name" in aws|delta|hugo|shfmt) ;; *) echo "Unsupported release: $name" >&2; exit 2;; esac
version="$(python3 "$lock" version "$name")"
temp="$(mktemp -d)"
trap 'rm -rf -- "$temp"' EXIT
python3 "$lock" fetch-artifact "$name" "$temp/artifact"
mkdir -p -- "$root/bin"

case "$name" in
    aws)
        unzip -q "$temp/artifact" -d "$temp"
        "$temp/aws/install" --install-dir "$root/aws-cli/$version" --bin-dir "$root/bin" --update
        ;;
    delta)
        tar -xzf "$temp/artifact" -C "$temp"
        install -m 0755 -- "$temp/delta-$version-x86_64-unknown-linux-gnu/delta" "$root/bin/delta"
        ;;
    hugo)
        tar -xzf "$temp/artifact" -C "$temp" hugo
        install -m 0755 -- "$temp/hugo" "$root/bin/hugo"
        ;;
    shfmt)
        install -m 0755 -- "$temp/artifact" "$root/bin/shfmt"
        ;;
esac
