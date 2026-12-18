"""Command line entry point for GTA 6 Low-End."""

from __future__ import annotations

import argparse
import sys

from . import APP_NAME, __version__
from .app import run


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="GTA6LowEnd",
        description=f"{APP_NAME} - unofficial open-world driving game prototype.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{APP_NAME} {__version__}",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Start without a window, then quit at once. Returns 0 on success.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    return run(self_test=args.self_test)


if __name__ == "__main__":
    sys.exit(main())
