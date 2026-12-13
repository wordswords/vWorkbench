#!/usr/bin/env python3
"""Run the deploy-lock command from this checkout."""

from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from vworkbench.deploy_lock import cli

    cli()
