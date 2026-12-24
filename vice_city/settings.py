"""User settings stored as a JSON file, with safe defaults and bounds."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, fields
from pathlib import Path

SETTINGS_DIR_NAME = ".gta6lowend"
SETTINGS_FILE_NAME = "settings.json"

DISPLAY_WINDOWED = "windowed"
DISPLAY_BORDERLESS = "borderless"
DISPLAY_FULLSCREEN = "fullscreen"
DISPLAY_MODES = (DISPLAY_WINDOWED, DISPLAY_BORDERLESS, DISPLAY_FULLSCREEN)
DISPLAY_MODE_LABELS = {
    DISPLAY_WINDOWED: "Windowed",
    DISPLAY_BORDERLESS: "Borderless",
    DISPLAY_FULLSCREEN: "Fullscreen",
}

# Choices shown in the settings screen. Values in the file may be any number
# inside the bounds below; the arrows step through these choices.
RESOLUTION_OPTIONS = (
    (1024, 576),
    (1280, 720),
    (1366, 768),
    (1600, 900),
    (1920, 1080),
    (1920, 1200),
)
FPS_CAP_OPTIONS = (0, 30, 60, 90, 120, 144)  # 0 means uncapped
DRAW_DISTANCE_OPTIONS = (100.0, 150.0, 200.0, 250.0, 300.0)

# Graphics detail: controls the distant LOD ring (Distant Horizons style) and fog distance.
GRAPHICS_LOW = "low"
GRAPHICS_MEDIUM = "medium"
GRAPHICS_HIGH = "high"
GRAPHICS_ULTRA = "ultra"
GRAPHICS_DETAIL_MODES = (GRAPHICS_LOW, GRAPHICS_MEDIUM, GRAPHICS_HIGH, GRAPHICS_ULTRA)
GRAPHICS_DETAIL_LABELS = {
    GRAPHICS_LOW: "Low",
    GRAPHICS_MEDIUM: "Medium",
    GRAPHICS_HIGH: "High",
    GRAPHICS_ULTRA: "Ultra",
}
# LOD ring radius in 100 m chunks for each detail level (0 = LOD ring off).
GRAPHICS_DETAIL_LOD_RADIUS = {
    GRAPHICS_LOW: 0,
    GRAPHICS_MEDIUM: 3,
    GRAPHICS_HIGH: 5,
    GRAPHICS_ULTRA: 7,
}


def lod_radius_for(detail: str) -> int:
    """Return the LOD ring radius in chunks for a graphics detail level."""
    return GRAPHICS_DETAIL_LOD_RADIUS.get(detail, GRAPHICS_DETAIL_LOD_RADIUS[GRAPHICS_MEDIUM])

# Renderer modes. Auto uses the GLSL shader on OpenGL 2.1+ and classic lights otherwise.
RENDERER_AUTO = "auto"
RENDERER_SHADER = "shader"
RENDERER_CLASSIC = "classic"
RENDERER_MODES = (RENDERER_AUTO, RENDERER_SHADER, RENDERER_CLASSIC)
RENDERER_LABELS = {
    RENDERER_AUTO: "Auto",
    RENDERER_SHADER: "Shader (GLSL)",
    RENDERER_CLASSIC: "Classic (no shader)",
}

WIDTH_RANGE = (640, 7680)
HEIGHT_RANGE = (480, 4320)
FPS_CAP_RANGE = (24, 1000)  # 0 is also valid and means uncapped
DRAW_DISTANCE_RANGE = (100.0, 300.0)
VOLUME_KEYS = ("master_volume", "music_volume", "effects_volume")
VOLUME_STEP = 0.1


@dataclass
class Settings:
    """Settings for the window, the renderer, the world view, and the audio mix."""

    width: int = 1280
    height: int = 720
    display_mode: str = DISPLAY_WINDOWED
    fps_cap: int = 0  # 0 means uncapped
    draw_distance: float = 200.0  # metres
    graphics_detail: str = GRAPHICS_MEDIUM  # low, medium, high, or ultra (LOD ring and fog)
    renderer: str = RENDERER_AUTO  # auto, shader (GLSL), or classic (fixed-function)
    master_volume: float = 1.0  # 0..1
    music_volume: float = 0.7  # 0..1
    effects_volume: float = 0.8  # 0..1

    def normalized(self) -> "Settings":
        """Return a copy with every value inside its allowed range."""
        fps_cap = _as_int(self.fps_cap, 0, 0, FPS_CAP_RANGE[1])
        if fps_cap != 0:
            fps_cap = max(FPS_CAP_RANGE[0], fps_cap)
        mode = self.display_mode if self.display_mode in DISPLAY_MODES else DISPLAY_WINDOWED
        detail = self.graphics_detail if self.graphics_detail in GRAPHICS_DETAIL_MODES else GRAPHICS_MEDIUM
        renderer = self.renderer if self.renderer in RENDERER_MODES else RENDERER_AUTO
        return Settings(
            width=_as_int(self.width, 1280, *WIDTH_RANGE),
            height=_as_int(self.height, 720, *HEIGHT_RANGE),
            display_mode=mode,
            fps_cap=fps_cap,
            draw_distance=round(
                _as_float(self.draw_distance, 200.0, *DRAW_DISTANCE_RANGE), 1
            ),
            graphics_detail=detail,
            renderer=renderer,
            master_volume=round(_as_float(self.master_volume, 1.0, 0.0, 1.0), 2),
            music_volume=round(_as_float(self.music_volume, 0.7, 0.0, 1.0), 2),
            effects_volume=round(_as_float(self.effects_volume, 0.8, 0.0, 1.0), 2),
        )


def _as_int(value, default: int, low: int, high: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return max(low, min(high, number))


def _as_float(value, default: float, low: float, high: float) -> float:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(number):
        return default
    return max(low, min(high, number))


def _as_bool(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def cycle_value(current, options: tuple, delta: int):
    """Step through the options shown in the settings screen, with wrap-around."""
    if not options or delta == 0:
        return current
    step = 1 if delta > 0 else -1
    if current in options:
        return options[(options.index(current) + step) % len(options)]
    ordered = sorted(options)
    if step > 0:
        return next((option for option in ordered if option > current), ordered[0])
    return next((option for option in reversed(ordered) if option < current), ordered[-1])


def step_volume(current: float, delta: int) -> float:
    """Change a volume by one step and keep it in the 0..1 range."""
    value = _as_float(current, 0.0, 0.0, 1.0) + (1 if delta > 0 else -1) * VOLUME_STEP
    return round(max(0.0, min(1.0, value)), 2)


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
    # Version 0.7.0 and earlier stored a `fullscreen` flag. Move it to display_mode.
    if "display_mode" not in data and "fullscreen" in data:
        data["display_mode"] = (
            DISPLAY_FULLSCREEN if _as_bool(data.get("fullscreen")) else DISPLAY_WINDOWED
        )
    known = {f.name for f in fields(Settings)}
    try:
        return Settings(**{k: v for k, v in data.items() if k in known}).normalized()
    except TypeError:
        return Settings()


def save_settings(settings: Settings, path: Path | None = None) -> Path:
    """Save settings to disk and return the file path. Writes through a temp file."""
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(asdict(settings.normalized()), indent=2) + "\n"
    temp_path = path.with_name(path.name + ".tmp")
    temp_path.write_text(text, encoding="utf-8")
    temp_path.replace(path)
    return path
