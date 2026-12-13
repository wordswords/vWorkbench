#!/usr/bin/env python3
"""Run the docker-release-steps command from this checkout."""

from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from vworkbench.docker_release_steps import cli

    cli()
