"""Find project files from source and from the packaged executable."""

from __future__ import annotations

import sys
from pathlib import Path


def project_root() -> Path:
    """Return the folder that holds `assets/`."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def asset_path(*parts: str) -> Path:
    """Return the full path of a file inside `assets/`."""
    return project_root().joinpath("assets", *parts)
