#!/usr/bin/env bash
# Store a single opt-in credential without executing or templating shell code.
set +x
set -euo pipefail
umask 077

case "${1:-}" in
    openai|deepseek|borg|mozilla-vpn) feature=$1 ;;
    *) echo "Usage: $0 {openai|deepseek|borg|mozilla-vpn}" >&2; exit 2 ;;
esac
if (($# != 1)); then
    echo "Pass exactly one feature." >&2
    exit 2
fi

dir="$HOME/.dotfiles/SECRETS"
if [[ -L "$dir" ]]; then
    echo "Refusing to use a symlink as the secrets directory: $dir" >&2
    exit 1
fi
mkdir -p -- "$dir"
chmod 700 -- "$dir"

target="$dir/$feature"
if [[ -L "$target" || ( -e "$target" && ! -f "$target" ) ]]; then
    echo "Refusing to replace a non-regular credential file: $target" >&2
    exit 1
fi
if [[ -e "$target" ]]; then
    read -r -p "Replace the stored $feature credential? [y/N] " answer </dev/tty
    [[ "$answer" == [yY] || "$answer" == [yY][eE][sS] ]] || exit 0
fi
if ! IFS= read -r -s -p "Enter $feature credential: " value </dev/tty; then
    printf '\nNo credential saved.\n' >&2
    exit 1
fi
printf '\n' >&2
if [[ -z "$value" ]]; then
    echo "No credential saved (empty input)." >&2
    exit 1
fi

tmp=$(mktemp -- "$dir/.credential.XXXXXXXX")
trap 'rm -f -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
printf '%s\n' "$value" >"$tmp"
mv -fT -- "$tmp" "$target"
printf 'Saved %s credential in %s\n' "$feature" "$target"
