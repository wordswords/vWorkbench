"""Expose only the vWorkbench dependencies matching Vim's embedded Python."""

import site
import sys
from pathlib import Path


def add_vworkbench_packages():
    root = Path.home() / ".local/share/vworkbench"
    name = "vim-" + sys.implementation.cache_tag
    env = root / "current/vim-python" / name
    major, minor = sys.version_info[:2]
    layout = Path("lib") / f"python{major}.{minor}" / "site-packages"
    packages = env / layout
    if not packages.is_dir():
        env = root / "venvs" / name
        if not (env / "pyvenv.cfg").is_file():
            return
        packages = env / layout
    if packages.is_dir():
        # Embedded Python must not populate caches in the sealed tree.
        sys.dont_write_bytecode = True
        # Process .pth files; prefer this environment over old user-site installs.
        site.addsitedir(str(packages))
        sys.path.remove(str(packages))
        sys.path.insert(0, str(packages))


add_vworkbench_packages()
