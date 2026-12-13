#!/usr/bin/env bash
set -euo pipefail

image_path="${1:?Usage: $0 <image>}"
bin_dir="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
# shellcheck source=bin/python-env-common.sh
source "$bin_dir/python-env-common.sh"
runtime="$(python3 "$bin_dir/deploy-lock.py" version cpython)"
env_dir="$VWB_PYTHON_ROOT/venvs/ocr-$runtime"
if [[ -x "$VWB_PYTHON_ROOT/current/bin/imageocr" ]]; then
    exec "$VWB_PYTHON_ROOT/current/bin/imageocr" "$image_path"
fi

if ! command -v tesseract >/dev/null 2>&1; then
    echo 'Tesseract not found. On AlmaLinux, run: sudo dnf install tesseract' >&2
    exit 1
fi
fingerprint="$(python3 "$bin_dir/deploy-lock.py" python-requirements ocr | sha256sum)"
stamp="$env_dir/.vworkbench-requirements"
if [[ ! -r "$stamp" || $(<"$stamp") != "$fingerprint" ]] ||
   ! "$env_dir/bin/python" -I -c 'import pytesseract, PIL' >/dev/null 2>&1; then
    "$bin_dir/install-uv.sh" >&2
    interpreter="$("$bin_dir/compile-python-almalinux.sh" --print-path "$runtime")"
    [[ -x "$interpreter" ]] || interpreter=$runtime
    vwb_venv_sync ocr "$env_dir" "$interpreter" >&2
    printf '%s\n' "$fingerprint" > "$stamp"
fi
exec "$env_dir/bin/python" -I "$bin_dir/imageocr.py" "$image_path"
