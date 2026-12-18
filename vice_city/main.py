"""Command line entry point for GTA 6 Low-End."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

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
        help="Start without a window, build the scene, then quit at once. Returns 0 on success.",
    )
    parser.add_argument(
        "--benchmark",
        type=float,
        nargs="?",
        const=10.0,
        default=0.0,
        metavar="SECONDS",
        help="Open the window, measure frame times for SECONDS (default 10), save benchmark.json, then quit.",
    )
    parser.add_argument(
        "--benchmark-out",
        type=Path,
        default=None,
        help="Write the benchmark result to this file instead of the user settings folder.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    return run(self_test=args.self_test, benchmark=args.benchmark, benchmark_out=args.benchmark_out)


if __name__ == "__main__":
    sys.exit(main())
