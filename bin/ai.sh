#!/usr/bin/env bash
set -euo pipefail
IFS=$'\n\t'

# Feed a single line read from stdin to sgpt (vim/Textomate helper).
shopt -s lastpipe
read -r prompt
sgpt="$HOME/.local/share/vworkbench/current/bin/sgpt"
[[ -x "$sgpt" ]] || sgpt="$HOME/.local/share/vworkbench/bin/sgpt"
exec "$HOME/.dotfiles/bin/with-vworkbench-secret.sh" openai "$sgpt" "$prompt"

