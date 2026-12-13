#!/usr/bin/env bash
set -euo pipefail

# Retired: the sealed headless payload contains only Alan Moore quotes.
exec python3 "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/deploy-lock.py" block bin/codelesscode-to-fortune.sh

# Legacy implementation kept below for reference.
bin_dir="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
temp="$(mktemp -d)"
trap 'rm -rf -- "$temp"' EXIT
python3 "$bin_dir/deploy-lock.py" checkout codelesscode "$temp/codelesscode"
cd "$temp/codelesscode/the-codeless-code/en-qi/"
"$bin_dir/concat-all-fortune-files-to-one-file.sh" .
mv combined_fortunes codelesscode_fortunes
mv combined_fortunes.dat codelesscode_fortunes.dat
sudo mv codelesscode_fortunes* /usr/local/share/fortune/
