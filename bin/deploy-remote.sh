#!/usr/bin/env bash
# Install one public SSH key and register a local shell function for login.
set -euo pipefail

usage() {
    echo "Usage: $0 [-i PUBLIC_KEY.pub] [HOST ALIAS]" >&2
    exit 2
}

public_key="$HOME/.ssh/id_rsa.pub"
while getopts ':i:' opt; do
    case "$opt" in
        i) public_key=$OPTARG ;;
        *) usage ;;
    esac
done
shift "$((OPTIND - 1))"

case $# in
    0)
        read -r -p "Remote hostname or IP (as ${USER}): " host
        read -r -p 'Local login alias: ' alias_name
        read -r -p "Install the public key on ${USER}@${host}? [y/N] " answer
        [[ "$answer" == [yY] || "$answer" == [yY][eE][sS] ]] || exit 0
        ;;
    2)
        host=$1
        alias_name=$2
        ;;
    *) usage ;;
esac

# Restrict all values that will appear in generated shell code.
if [[ ! "$alias_name" =~ ^[a-zA-Z_][a-zA-Z0-9_]*$ ||
      ! "${USER}" =~ ^[a-zA-Z_][a-zA-Z0-9_.-]*$ ||
      ! "$host" =~ ^([a-zA-Z0-9][a-zA-Z0-9.-]*|[a-fA-F0-9]*:[a-fA-F0-9:]+)$ ]]; then
    echo 'Invalid hostname, username, or shell function name.' >&2
    exit 2
fi
if [[ "$public_key" == *.pub && -f "$public_key" && -r "$public_key" ]]; then
    mapfile -n 2 -t key_lines < "$public_key"
else
    key_lines=()
fi
if (( ${#key_lines[@]} != 1 )) || [[ ! "${key_lines[0]}" =~ ^(ssh-|ecdsa-|sk-) ]] ||
      ! ssh-keygen -l -f "$public_key" >/dev/null 2>&1; then
    echo "Not a readable SSH public key: $public_key" >&2
    exit 1
fi

destination="${USER}@${host}"
ssh-copy-id -i "$public_key" -- "$destination"

umask 077
printf -v alias_line '%s () { command ssh -t %q "$@"; }' "$alias_name" "$destination"
for file in "$HOME/.bash_aliases" "$HOME/.zsh_aliases"; do
    if ! grep -Fxq -- "$alias_line" "$file" 2>/dev/null; then
        printf '\n%s\n' "$alias_line" >>"$file"
    fi
done
printf 'Public key installed. Open a new shell and run %s to connect.\n' "$alias_name"
