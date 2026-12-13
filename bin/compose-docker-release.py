#!/usr/bin/env python3
"""Run the compose-docker-release command from this checkout."""

from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from vworkbench.compose_docker_release import cli

    cli()
