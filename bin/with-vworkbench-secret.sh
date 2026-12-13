#!/usr/bin/env bash
# Give a credential to one command, without sourcing a credentials file.
set +x
set -euo pipefail

if (( $# < 2 )); then
    echo "Usage: $0 {openai|deepseek|borg|mozilla-vpn} COMMAND [ARG ...]" >&2
    exit 2
fi
feature=$1
shift
case "$feature" in
    openai) variable=OPENAI_API_KEY ;;
    deepseek) variable=DEEPSEEK_API_KEY ;;
    borg) variable=BORG_PASSPHRASE ;;
    mozilla-vpn) variable=MOZ_TOKEN ;;
    *) echo "Unknown vWorkbench credential feature: $feature" >&2; exit 2 ;;
esac

dir="$HOME/.dotfiles/SECRETS"
file="$dir/$feature"
# Prefer an explicitly provided environment value. If nothing is stored, let
# the application use its own login/configuration mechanism.
if [[ -z "${!variable:-}" && ( -e "$file" || -L "$file" ) ]]; then
    if [[ -L "$dir" || ! -O "$dir" || $(stat -c '%a' -- "$dir") != 700 ||
          -L "$file" || ! -f "$file" || ! -O "$file" || $(stat -c '%a' -- "$file") != 600 ]]; then
        printf 'Refusing unsafe credential path: %s (expected an owned 0700 directory and 0600 file, neither a symlink)\n' "$file" >&2
        exit 1
    fi
    if ! IFS= read -r value <"$file" || [[ -z "$value" ]]; then
        printf 'Invalid credential file: %s; re-enter it with setup-secrets-dir.sh.\n' "$file" >&2
        exit 1
    fi
    export "$variable=$value"
fi
exec "$@"
