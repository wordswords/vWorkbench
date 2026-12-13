#!/usr/bin/env bash

# Fail closed until this installer's full dependency set is locked.
exec python3 "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/deploy-lock.py" block bin/install-playwrite-for-aider.sh
set -Eeuo pipefail

bin_dir="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
# shellcheck source=bin/python-env-common.sh
source "$bin_dir/python-env-common.sh"

log() {
  printf '\n[%s] %s\n' "$(date '+%F %T')" "$*"
}

require_root_sudo() {
  if ! command -v sudo >/dev/null 2>&1; then
    echo "Error: sudo is required but not installed."
    exit 1
  fi
}

detect_pkg_manager() {
  if command -v apt >/dev/null 2>&1; then
    PKG_MGR="apt"
  elif command -v dnf >/dev/null 2>&1; then
    PKG_MGR="dnf"
  elif command -v yum >/dev/null 2>&1; then
    PKG_MGR="yum"
  else
    echo "Error: neither apt, dnf nor yum was found."
    exit 1
  fi
}

install_system_packages() {
  log "Installing system packages"
  
  if [[ "${PKG_MGR}" == "apt" ]]; then
    sudo apt update
    sudo apt install -y \
      git \
      curl \
      ca-certificates \
      libnss3 \
      libnspr4 \
      libatk1.0-0 \
      libatk-bridge2.0-0 \
      libatspi2.0-0 \
      libcups2 \
      libdrm2 \
      libxcomposite1 \
      libxdamage1 \
      libxext6 \
      libxfixes3 \
      libxrandr2 \
      libxkbcommon0 \
      libgbm1 \
      libpango-1.0-0 \
      libcairo2 \
      libasound2 \
      libgtk-3-0 \
      xfonts-100dpi \
      xfonts-75dpi \
      xauth \
      libatomic1
  else
    # dnf/yum packages (existing)
    sudo "${PKG_MGR}" install -y \
      git \
      curl \
      ca-certificates \
      nss \
      nspr \
      atk \
      at-spi2-atk \
      at-spi2-core \
      cups-libs \
      libdrm \
      libXcomposite \
      libXdamage \
      libXext \
      libXfixes \
      libXrandr \
      libxkbcommon \
      mesa-libgbm \
      pango \
      alsa-lib \
      gtk3 \
      xorg-x11-fonts-Type1 \
      xorg-x11-xauth \
      libatomic
  fi
}

install_aider_and_playwright() {
  log "Installing Aider with Playwright in its uv tool environment"
  "$bin_dir/install-uv.sh"
  vwb_uv_tool install --python 3.12 --with playwright 'aider-chat[playwright]'
  local tools_dir
  tools_dir="$(vwb_uv_tool dir)"
  aider_python="$tools_dir/aider-chat/bin/python"
  "$aider_python" -m playwright install chromium
}

verify_install() {
  "$VWB_TOOL_BIN/aider" --version
  log "Testing Playwright import and Chromium launch"
  "$aider_python" - <<'PY'
from playwright.sync_api import sync_playwright
print("Playwright Python import OK")
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    page.set_content("<title>ok</title><h1>Hello</h1>")
    print("Chromium launch OK")
    browser.close()
PY
}

main() {
  require_root_sudo
  detect_pkg_manager
  install_system_packages
  install_aider_and_playwright
  verify_install
  printf '\nRun %s/aider-wrapper.sh to start Aider.\n' "$bin_dir"
}

main "$@"
