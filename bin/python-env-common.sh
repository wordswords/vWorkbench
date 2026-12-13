#!/usr/bin/env bash
# vWorkbench tools use hash-locked wheels and private virtual environments.
: "${bin_dir:?the sourcing script must set bin_dir}"
VWB_PYTHON_ROOT="$HOME/.local/share/vworkbench"
VWB_TOOL_BIN="$VWB_PYTHON_ROOT/bin"

vwb_runtime_tool() {
    if [[ -x "$VWB_PYTHON_ROOT/current/bin/$1" ]]; then
        printf '%s\n' "$VWB_PYTHON_ROOT/current/bin/$1"
    else
        printf '%s\n' "$VWB_TOOL_BIN/$1"
    fi
}

vwb_uv() {
    local version
    version="$(python3 "$bin_dir/deploy-lock.py" version uv)" || return
    "$VWB_PYTHON_ROOT/uv/$version/uv" --no-config "$@"
}

vwb_venv_sync() (
    local profile=$1 env_dir=$2 interpreter=$3 requirements abi
    abi="$(python3 "$bin_dir/deploy-lock.py" python-requirements "$profile" --abi)" || return
    requirements="$(mktemp)" || return
    trap 'rm -f -- "$requirements"' EXIT
    python3 "$bin_dir/deploy-lock.py" python-requirements "$profile" >"$requirements" || return
    if [[ ! -f "$env_dir/pyvenv.cfg" ]]; then
        mkdir -p -- "$(dirname -- "$env_dir")" || return
        vwb_uv venv --no-python-downloads --python "$interpreter" "$env_dir" || return
    fi
    if ! "$env_dir/bin/python" -I -c 'import sys; sys.exit(sys.prefix == sys.base_prefix or sys.implementation.cache_tag != sys.argv[1])' "$abi"; then
        printf 'Environment does not match locked ABI %s: %s\n' "$abi" "$env_dir" >&2
        return 1
    fi
    vwb_uv pip sync --no-python-downloads --only-binary :all: --require-hashes --python "$env_dir/bin/python" "$requirements"
)

vwb_install_tool() {
    local profile=$1 executable=$2 runtime interpreter env_dir
    runtime="$(python3 "$bin_dir/deploy-lock.py" version cpython)" || return
    interpreter="$( "$bin_dir/compile-python-almalinux.sh" --print-path "$runtime")" || return
    if [[ ! -x "$interpreter" ]]; then
        interpreter=$runtime
    fi
    env_dir="$VWB_PYTHON_ROOT/locked-tools/$profile-$runtime"
    if [[ -x "$env_dir/bin/python" && "$("$env_dir/bin/python" -I -c 'import platform; print(platform.python_version())')" != "$runtime" ]]; then
        echo "Wrong Python version in $env_dir; move it aside and retry." >&2
        return 1
    fi
    vwb_venv_sync "$profile" "$env_dir" "$interpreter" || return
    [[ -x "$env_dir/bin/$executable" ]] || return
    mkdir -p -- "$VWB_TOOL_BIN" || return
    ln -sfT -- "$env_dir/bin/$executable" "$VWB_TOOL_BIN/$executable"
}
