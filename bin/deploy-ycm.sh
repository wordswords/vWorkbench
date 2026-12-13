#!/usr/bin/env bash

# Fail closed until this installer's full dependency set is locked.
exec python3 "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/deploy-lock.py" block bin/deploy-ycm.sh
# Install YouCompleteMe prerequisites and compile the plugin.
# Assumes node is already installed.

set -euo pipefail
IFS=$'\n\t'

readonly YCM_DIR="$HOME/.vim/bundle/YouCompleteMe"

# Reuse a suitable distro interpreter without modifying it, or use an exact,
# private CPython build. Do not discover old /usr/local builds via PATH.
bin_dir="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
python_version="${PYTHON_VERSION:-3.12.0}"
builder="$bin_dir/compile-python-almalinux.sh"
private_python="$("$builder" --print-path "$python_version")"
ycm_python_file="$HOME/.local/share/vworkbench/ycm-python"
if [[ -n "${YCM_PYTHON:-}" ]]; then
    # Preserve symlinks: an explicit override can point at a venv launcher.
    if ! selected_python="$(command -v -- "$YCM_PYTHON")"; then
        printf 'YCM_PYTHON is not executable: %s\n' "$YCM_PYTHON" >&2
        exit 1
    fi
    YCM_PYTHON="$(realpath -s -- "$selected_python")"
elif [[ -x "$private_python" ]]; then
    "$builder" "$python_version" # Validate the existing private build.
    YCM_PYTHON="$private_python"
elif /usr/bin/python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
    YCM_PYTHON=/usr/bin/python3
else
    # Only the native build prerequisites use the package manager. The
    # CPython configure, build and install run unprivileged under HOME.
    sudo dnf install -y gcc make wget tar openssl-devel bzip2-devel \
        libffi-devel zlib-devel sqlite-devel readline-devel ncurses-devel xz-devel
    "$builder" "$python_version"
    YCM_PYTHON="$private_python"
fi
if ! "$YCM_PYTHON" -I -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
    printf 'YouCompleteMe requires Python 3.12 or newer: %s\n' "$YCM_PYTHON" >&2
    exit 1
fi
printf 'Using Python for YCM: %s (%s)\n' "$YCM_PYTHON" "$("$YCM_PYTHON" -I --version)"

# Skip only if the existing build used this same interpreter.
if [[ -f "$ycm_python_file" && $(<"$ycm_python_file") == "$YCM_PYTHON" ]] \
   && [[ -e "$YCM_DIR/third_party/ycmd/.git" ]] \
   && find "$YCM_DIR/third_party/ycmd" -name 'ycm_core*.so' -print -quit | grep -q .; then
    echo "YouCompleteMe already built at ${YCM_DIR}; skipping clone and compile."
    exit 0
fi

# System prerequisites.
sudo dnf install -y mono-complete golang
sudo dnf install -y java-latest-openjdk java-latest-openjdk-devel

# A private CPython already contains its matching headers. Do not install
# distro Python development packages to build against a different interpreter.
sudo dnf install -y gcc make
if [[ "$YCM_PYTHON" == /usr/bin/python3 ]]; then
    sudo dnf install -y python3-devel python3-setuptools
fi

# Fetch a fresh copy of YouCompleteMe.
rm -rf "${YCM_DIR}"
mkdir -p "${YCM_DIR}"
git clone git@github.com:ycm-core/YouCompleteMe.git "${YCM_DIR}"

# Compile semantic completers.
(
    cd "${YCM_DIR}"
    git submodule update --init --recursive
    "$YCM_PYTHON" -E -s install.py --cs-completer --ts-completer --rust-completer --java-completer
)

# The Vim client must launch ycmd with the same interpreter used for its build.
mkdir -p -- "$(dirname -- "$ycm_python_file")"
python_record="$(mktemp -- "${ycm_python_file}.XXXXXXXX")"
trap 'rm -f -- "$python_record"' EXIT
printf '%s\n' "$YCM_PYTHON" > "$python_record"
mv -fT -- "$python_record" "$ycm_python_file"
