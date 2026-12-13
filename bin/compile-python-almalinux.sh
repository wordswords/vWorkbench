#!/usr/bin/env bash
# Build a private CPython for vWorkbench. Never install as root or edit PATH,
# alternatives, linker configuration, or any system Python directory.
set -euo pipefail

print_path=0
if [[ "${1:-}" == --print-path ]]; then
    print_path=1
    shift
fi
bin_dir="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
locked_version="$(python3 "$bin_dir/deploy-lock.py" version cpython)"
version="${1:-$locked_version}"
if (( $# > 1 )) || [[ ! "$version" =~ ^3\.[0-9]+\.[0-9]+$ ]]; then
    echo "Usage: $0 [--print-path] [3.MINOR.PATCH]" >&2
    exit 2
fi
if [[ ${HOME:-} != /* ]]; then
    echo 'HOME must be an absolute path.' >&2
    exit 2
fi

root="$HOME/.local/share/vworkbench/cpython"
prefix="$root/$version"
relative_bin="bin/python${version%.*}"
target="$prefix/$relative_bin"
if (( print_path )); then
    printf '%s\n' "$target"
    exit 0
fi
if [[ "$version" != "$locked_version" ]]; then
    printf 'CPython %s is not locked; expected %s in deploy.versions.yaml.\n' "$version" "$locked_version" >&2
    exit 1
fi
if (( EUID == 0 )); then
    echo 'Run this script as your regular user, not with sudo.' >&2
    exit 1
fi
umask 077

validate_python() {
    local interpreter=$1 expected_prefix=$2
    "$interpreter" -c '
import bz2, ctypes, decimal, hashlib, lzma, os, site, sqlite3, ssl, sys, zlib
import sysconfig
assert ".".join(map(str, sys.version_info[:3])) == sys.argv[1], sys.version
assert os.path.realpath(sys.base_prefix) == os.path.realpath(sys.argv[2]), sys.base_prefix
assert not sysconfig.get_config_var("Py_ENABLE_SHARED"), "unexpected shared libpython"
assert sys.flags.ignore_environment and not site.ENABLE_USER_SITE, "Python paths not isolated"
' "$version" "$expected_prefix"
}

if [[ -e "$prefix" || -L "$prefix" ]]; then
    if [[ ! -L "$prefix" && -x "$target" ]] && validate_python "$target" "$prefix"; then
        printf 'CPython %s already installed at %s\n' "$version" "$target"
        exit 0
    fi
    printf 'Existing private installation failed validation: %s\nMove it aside before rebuilding.\n' "$prefix" >&2
    exit 1
fi

# The caller provisions native build prerequisites. Both the build and the
# staged installation live under this user's home, on the destination FS.
mkdir -p -- "$root"
work_dir="$(mktemp -d -- "$root/.build-$version.XXXXXXXX")"
trap 'rm -rf -- "$work_dir"' EXIT
trap 'exit 1' HUP INT TERM
cd "$work_dir"

unset PYTHONHOME PYTHONPATH LD_LIBRARY_PATH LD_PRELOAD
archive="Python-$version.tgz"
python3 "$bin_dir/deploy-lock.py" fetch-artifact cpython "$work_dir/$archive"
tar -xzf "$archive"
cd "Python-$version"

# A private prefix and static libpython keep this build out of the system
# interpreter and dynamic loader's way. Do not bootstrap pip into this prefix.
./configure --prefix="$prefix" --disable-shared --with-ensurepip=no
make -j "$(nproc)"
make altinstall DESTDIR="$work_dir/stage"
staged_prefix="$work_dir/stage$prefix"
staged_bin="$staged_prefix/$relative_bin"
# The same Python minor version can otherwise share ~/.local/lib/pythonX.Y
# with distro Python. Reject ambient Python paths and disable the user site.
# Keep the real binary beside the launcher so CPython finds its own stdlib.
mv -- "$staged_bin" "$staged_bin.real"
cat > "$staged_bin" <<'LAUNCHER'
#!/bin/sh
unset PYTHONHOME PYTHONPATH PYTHONUSERBASE
export PYTHONNOUSERSITE=1
exec "$0.real" -E -s "$@"
LAUNCHER
chmod 700 -- "$staged_bin"
validate_python "$staged_bin" "$staged_prefix"
# Publish only a verified install. A concurrent build may have published it
# first; never overwrite it or merge files into it.
mv -T -n -- "$staged_prefix" "$prefix"
validate_python "$target" "$prefix"
printf 'Installed private CPython %s at %s\n' "$version" "$target"
