"""Best delivery scores stored as a small JSON file in the user folder.

The file sits next to settings.json: `~/.gta6lowend/records.json` (on
Windows, `%USERPROFILE%\\.gta6lowend\\records.json`). Bad values are clamped
or replaced by defaults, and a missing or broken file gives zero scores.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .settings import settings_path

RECORDS_FILE_NAME = "records.json"
MAX_SCORE = 10_000_000


@dataclass
class Records:
    """Best delivery cash and deliveries over all runs."""

    best_cash: int = 0
    best_deliveries: int = 0

    def normalized(self) -> "Records":
        return Records(
            best_cash=_score(self.best_cash),
            best_deliveries=min(MAX_SCORE, _score(self.best_deliveries)),
        )


def _score(value) -> int:
    if isinstance(value, bool):
        return 0
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return 0
    return max(0, min(MAX_SCORE, number))


def records_path() -> Path:
    return settings_path().with_name(RECORDS_FILE_NAME)


def load_records(path: Path | None = None) -> Records:
    """Load the best scores. Return zeros if the file is missing or invalid."""
    path = path or records_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Records()
    if not isinstance(data, dict):
        return Records()
    return Records(
        best_cash=data.get("best_cash", 0),
        best_deliveries=data.get("best_deliveries", 0),
    ).normalized()


def save_records(records: Records, path: Path | None = None) -> Path:
    """Save the best scores to disk and return the file path. Uses a temp file."""
    path = path or records_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(asdict(records.normalized()), indent=2) + "\n"
    temp_path = path.with_name(path.name + ".tmp")
    temp_path.write_text(text, encoding="utf-8")
    temp_path.replace(path)
    return path
