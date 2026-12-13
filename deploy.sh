#!/usr/bin/env bash
# Deploy only dependencies with an enforceable lock, never refresh it implicitly.
set -euo pipefail
root="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
lock="$root/bin/deploy-lock.py"
if (( $# == 0 )); then
    exec python3 "$root/bin/deploy-full.py" auto
fi
case "$1" in
    --check)
        if (( $# > 1 )); then
            shift
            exec python3 "$root/bin/deploy-full.py" full "$@" --check
        fi
        exec python3 "$lock" check
        ;;
    build-payload)
        shift
        exec python3 "$root/bin/build-payload.py" "$@"
        ;;
    desktop-wsl2|desktop-almalinux)
        target=${1#desktop-}
        shift
        exec python3 "$root/bin/deploy-desktop.py" "$target" "$@"
        ;;
    auto|capture-base|full-spec|stage-rpms|seal-full|full)
        exec python3 "$root/bin/deploy-full.py" "$@"
        ;;
    capture|resolve-python|git-group|checkout|version)
        exec python3 "$lock" "$@"
        ;;
    python-tools)
        "$root/bin/install-python-tools.sh"
        "$root/bin/install-yt-clip.sh"
        "$root/bin/deploy-vibe-coding-tools.sh"
        ;;
    *)
        echo "Usage: $0 [auto | --check [PROFILE BUNDLE] | capture-base [--name NAME [--write]] | full-spec BASE RESULT | build-payload BUNDLE BASE RESULT | stage-rpms BASE RESULT BUNDLE | seal-full PROFILE BUNDLE [--write] | full PROFILE BUNDLE | desktop-{wsl2,almalinux} [PROFILE BUNDLE [--check]] | capture [--host] [--remote] [--write] | resolve-python PROFILE PYTHON [--write] | git-group GROUP | checkout NAME DEST | version NAME | python-tools]" >&2
        exit 2
        ;;
esac
