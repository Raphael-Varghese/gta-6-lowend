"""User settings stored as a JSON file, with safe defaults."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

SETTINGS_DIR_NAME = ".gta6lowend"
SETTINGS_FILE_NAME = "settings.json"


@dataclass
class Settings:
    """Settings used by the game window in stage 1."""

    width: int = 1280
    height: int = 720
    fullscreen: bool = False
    fps_cap: int = 0  # 0 means uncapped


def settings_path() -> Path:
    return Path.home() / SETTINGS_DIR_NAME / SETTINGS_FILE_NAME


def load_settings(path: Path | None = None) -> Settings:
    """Load settings. Return defaults if the file is missing or invalid."""
    path = path or settings_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    if not isinstance(data, dict):
        return Settings()
    known = {f.name for f in fields(Settings)}
    return Settings(**{k: v for k, v in data.items() if k in known})


def save_settings(settings: Settings, path: Path | None = None) -> Path:
    """Save settings to disk and return the file path."""
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(settings), indent=2) + "\n", encoding="utf-8")
    return path
