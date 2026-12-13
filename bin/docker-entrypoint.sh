#!/usr/bin/env bash
# The runtime image runs this as the unprivileged workbench user.
set -euo pipefail
case ${1:-shell} in
    shell) shift || true; exec zsh -il "$@" ;;
    idle) exec sleep infinity ;;
    test) exec python3 -B "$HOME/.dotfiles/bin/docker-release-steps.py" installed ;;
    *) exec "$@" ;;
esac
