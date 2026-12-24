"""Game shell: menu/pause state machine, window properties, and FPS cap helpers."""

from __future__ import annotations

from panda3d.core import ClockObject, WindowProperties

from .settings import (
    DISPLAY_BORDERLESS,
    DISPLAY_FULLSCREEN,
    Settings,
)

LOADING = "loading"
MENU = "menu"
PLAYING = "playing"
PAUSED = "paused"
SETTINGS = "settings"


class Shell:
    """Small state machine for loading, the main menu, play, pause, and settings."""

    def __init__(self, start_state: str = MENU) -> None:
        self.state = start_state if start_state in (LOADING, MENU, PLAYING) else MENU
        self.settings_parent = MENU  # screen that opened the settings screen

    def finish_loading(self) -> bool:
        """Close the startup loading screen and show the main menu."""
        if self.state != LOADING:
            return False
        self.state = MENU
        return True

    def start_game(self) -> bool:
        """Start the game from the main menu."""
        if self.state != MENU:
            return False
        self.state = PLAYING
        return True

    def pause(self) -> bool:
        """Freeze the game and open the pause menu."""
        if self.state != PLAYING:
            return False
        self.state = PAUSED
        return True

    def resume(self) -> bool:
        """Close the pause menu and continue the game."""
        if self.state != PAUSED:
            return False
        self.state = PLAYING
        return True

    def open_settings(self) -> bool:
        """Open settings from the main menu or the pause menu."""
        if self.state not in (MENU, PAUSED):
            return False
        self.settings_parent = self.state
        self.state = SETTINGS
        return True

    def close_settings(self) -> bool:
        """Return from settings to the screen that opened it."""
        if self.state != SETTINGS:
            return False
        self.state = self.settings_parent
        return True

    def to_menu(self) -> bool:
        """Leave a running or paused game and show the main menu."""
        if self.state not in (PLAYING, PAUSED):
            return False
        self.state = MENU
        return True


def window_properties(
    settings: Settings,
    title: str,
    desktop_size: tuple[int, int] | None = None,
    cursor_hidden: bool | None = None,
) -> WindowProperties:
    """Build the Panda3D window properties for the chosen display mode and resolution."""
    props = WindowProperties()
    props.setTitle(title)
    if settings.display_mode == DISPLAY_FULLSCREEN:
        props.setUndecorated(False)
        props.setFullscreen(True)
    elif settings.display_mode == DISPLAY_BORDERLESS:
        if desktop_size is None:
            desktop_size = (settings.width, settings.height)
        props.setFullscreen(False)
        props.setUndecorated(True)
        props.setOrigin(0, 0)
        props.setSize(int(desktop_size[0]), int(desktop_size[1]))
    else:  # windowed
        props.setFullscreen(False)
        props.setUndecorated(False)
        props.setSize(int(settings.width), int(settings.height))
        if desktop_size is None:
            props.setOrigin(0, 0)
        else:
            dw, dh = int(desktop_size[0]), int(desktop_size[1])
            props.setOrigin(max(0, (dw - int(settings.width)) // 2), max(0, (dh - int(settings.height)) // 2))
    if cursor_hidden is not None:
        props.setCursorHidden(cursor_hidden)
    return props


def apply_fps_cap(clock, fps_cap: int) -> None:
    """Limit the frame rate, or remove the limit when the cap is 0."""
    cap = int(fps_cap)
    if cap > 0:
        clock.setMode(ClockObject.MLimited)
        clock.setFrameRate(float(cap))
    else:
        clock.setMode(ClockObject.MNormal)
