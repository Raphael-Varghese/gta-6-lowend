"""DirectGUI screens for the main menu, pause menu, and settings.

Each screen is a small list of rows. Mouse users click buttons and arrows;
keyboard users move with Up/Down, change choices with Left/Right, and choose
with Enter or Space. The settings rows change the shared Settings object
through callbacks, so a change takes effect and is saved at once.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping

from direct.gui.DirectGui import DirectButton, DirectFrame
from direct.gui.OnscreenText import OnscreenText
from panda3d.core import TextNode

from .. import APP_NAME, __version__
from ..settings import (
    DISPLAY_MODE_LABELS,
    DISPLAY_MODES,
    DRAW_DISTANCE_OPTIONS,
    FPS_CAP_OPTIONS,
    GRAPHICS_DETAIL_LABELS,
    GRAPHICS_DETAIL_MODES,
    RENDERER_LABELS,
    RENDERER_MODES,
    RESOLUTION_OPTIONS,
    Settings,
    cycle_value,
    step_volume,
)
from ..shell import MENU, PAUSED, SETTINGS

TEXT_COLOR = (0.95, 0.93, 0.98, 1.0)
TITLE_COLOR = (1.0, 0.78, 0.88, 1.0)
DIM_COLOR = (0.72, 0.72, 0.84, 1.0)
SUBTITLE_COLOR = (0.86, 0.90, 1.0, 1.0)
SHADOW = (0.0, 0.0, 0.0, 0.7)
OVERLAY_COLOR = (0.035, 0.025, 0.07, 0.86)
FOCUS_COLOR = (0.92, 0.40, 0.62, 0.30)


@dataclass
class RowSpec:
    """One row of a menu screen."""

    name: str
    label: str
    kind: str  # "action" or "choice"
    on_activate: Callable[[], None] | None = None
    on_adjust: Callable[[int], None] | None = None
    value: Callable[[], str] | None = None


class _RowWidget:
    """Visual and clickable parts of one row."""

    def __init__(
        self,
        screen_root,
        spec: RowSpec,
        y: float,
        on_activate: Callable[[], None],
        on_adjust: Callable[[int], None],
    ) -> None:
        self.spec = spec
        self.highlight = DirectFrame(
            parent=screen_root,
            frameColor=FOCUS_COLOR,
            frameSize=(-0.90, 0.90, -0.052, 0.052),
            pos=(0.0, 0.02, y),
            relief=None,
        )
        self.highlight.hide()
        common = dict(
            parent=screen_root,
            relief=None,
            frameColor=(0.0, 0.0, 0.0, 0.0),
            clickSound=None,
            rolloverSound=None,
            pressEffect=False,
            text_fg=TEXT_COLOR,
            text_shadow=SHADOW,
        )
        self.label = None
        self.left = None
        self.button = None
        self.value_button = None
        self.right = None
        if spec.kind == "action":
            self.button = DirectButton(
                text=spec.label,
                pos=(0.0, 0.0, y),
                scale=0.072,
                command=on_activate,
                **common,
            )
        else:
            self.label = OnscreenText(
                text=spec.label,
                pos=(-0.82, y),
                scale=0.057,
                fg=TEXT_COLOR,
                align=TextNode.ALeft,
                shadow=SHADOW,
                parent=screen_root,
            )
            self.left = DirectButton(
                text="<",
                pos=(-0.08, 0.0, y),
                scale=0.075,
                frameSize=(-0.055, 0.055, -0.055, 0.055),
                command=lambda: on_adjust(-1),
                **common,
            )
            self.value_button = DirectButton(
                text="",
                pos=(0.29, 0.0, y),
                scale=0.060,
                command=lambda: on_adjust(1),
                **common,
            )
            self.right = DirectButton(
                text=">",
                pos=(0.67, 0.0, y),
                scale=0.075,
                frameSize=(-0.055, 0.055, -0.055, 0.055),
                command=lambda: on_adjust(1),
                **common,
            )
            self.refresh()

    def refresh(self) -> None:
        if self.value_button is not None and self.spec.value is not None:
            self.value_button["text"] = self.spec.value()
            self.value_button.resetFrameSize()  # keep the click area as wide as the text

    def set_focused(self, focused: bool) -> None:
        if focused:
            self.highlight.show()
        else:
            self.highlight.hide()


class _MenuScreen:
    """One full-screen menu with a title, subtitle, rows, and footer help."""

    def __init__(
        self,
        showbase,
        title: str,
        subtitle: str,
        footer: str,
        specs: tuple[RowSpec, ...],
        *,
        on_click: Callable[[], None],
        title_z: float,
        subtitle_z: float,
        start_z: float,
        spacing: float,
        title_scale: float = 0.10,
        footer_z: float = -0.86,
    ) -> None:
        self.root = DirectFrame(
            parent=showbase.aspect2d,
            frameColor=OVERLAY_COLOR,
            frameSize=(-4.0, 4.0, -2.0, 2.0),
            relief=None,
        )
        OnscreenText(
            text=title,
            pos=(0.0, title_z),
            scale=title_scale,
            fg=TITLE_COLOR,
            align=TextNode.ACenter,
            shadow=SHADOW,
            parent=self.root,
        )
        OnscreenText(
            text=subtitle,
            pos=(0.0, subtitle_z),
            scale=0.040,
            fg=SUBTITLE_COLOR,
            align=TextNode.ACenter,
            shadow=SHADOW,
            parent=self.root,
        )
        OnscreenText(
            text=footer,
            pos=(0.0, footer_z),
            scale=0.032,
            fg=DIM_COLOR,
            align=TextNode.ACenter,
            shadow=SHADOW,
            parent=self.root,
        )
        self._on_click = on_click
        self.rows: list[_RowWidget] = []
        self._rows_by_name: dict[str, _RowWidget] = {}
        self._focus = 0
        for index, spec in enumerate(specs):
            y = start_z - index * spacing
            widget = _RowWidget(
                self.root,
                spec,
                y,
                on_activate=lambda index=index: self._activate_row(index),
                on_adjust=lambda delta, index=index: self._adjust_row(index, delta),
            )
            self.rows.append(widget)
            self._rows_by_name[spec.name] = widget
        self.root.hide()

    def show(self) -> None:
        self.refresh()
        self.root.show()
        self.set_focus(0)

    def hide(self) -> None:
        self.root.hide()

    def refresh(self) -> None:
        for row in self.rows:
            row.refresh()

    def value_text(self, name: str) -> str:
        """Text currently shown for a choice row (used by checks)."""
        return str(self._rows_by_name[name].value_button["text"])

    def set_focus(self, index: int) -> None:
        if not self.rows:
            return
        self._focus = index % len(self.rows)
        for i, row in enumerate(self.rows):
            row.set_focused(i == self._focus)

    def _click(self) -> None:
        if self._on_click is not None:
            self._on_click()

    def _activate_row(self, index: int) -> None:
        self.set_focus(index)
        spec = self.rows[index].spec
        if spec.kind != "action" or spec.on_activate is None:
            return
        self._click()
        spec.on_activate()

    def _adjust_row(self, index: int, delta: int) -> None:
        self.set_focus(index)
        spec = self.rows[index].spec
        if spec.kind != "choice" or spec.on_adjust is None:
            return
        self._click()
        spec.on_adjust(delta)
        self.refresh()

    def handle_key(self, key: str) -> bool:
        """Apply one interface key. Return True when the key was used."""
        if not self.rows:
            return False
        if key in ("arrow_up", "up"):
            self.set_focus((self._focus - 1) % len(self.rows))
            return True
        if key in ("arrow_down", "down"):
            self.set_focus((self._focus + 1) % len(self.rows))
            return True
        spec = self.rows[self._focus].spec
        if key in ("arrow_left", "left"):
            if spec.kind == "choice" and spec.on_adjust is not None:
                self._adjust_row(self._focus, -1)
                return True
            return False
        if key in ("arrow_right", "right"):
            if spec.kind == "choice" and spec.on_adjust is not None:
                self._adjust_row(self._focus, 1)
                return True
            return False
        if key in ("enter", "return", "space"):
            if spec.kind == "action" and spec.on_activate is not None:
                self._activate_row(self._focus)
                return True
        return False


class GameMenus:
    """Own the three menu screens and send user choices to the application."""

    def __init__(
        self,
        showbase,
        settings_provider: Callable[[], Settings],
        callbacks: Mapping[str, Callable],
    ) -> None:
        self._get_settings = settings_provider
        self._callbacks = dict(callbacks)

        main_specs = (
            RowSpec("play", "Play", "action", on_activate=lambda: self._call("on_play")),
            RowSpec("settings", "Settings", "action", on_activate=self._open_settings),
            RowSpec("quit", "Quit", "action", on_activate=lambda: self._call("on_quit")),
        )
        pause_specs = (
            RowSpec("resume", "Resume", "action", on_activate=lambda: self._call("on_resume")),
            RowSpec("settings", "Settings", "action", on_activate=self._open_settings),
            RowSpec(
                "main_menu",
                "Main Menu",
                "action",
                on_activate=lambda: self._call("on_main_menu"),
            ),
            RowSpec("quit", "Quit", "action", on_activate=lambda: self._call("on_quit")),
        )
        settings_specs = (
            RowSpec(
                "resolution",
                "Resolution",
                "choice",
                on_adjust=self._adjust_resolution,
                value=self._resolution_text,
            ),
            RowSpec(
                "display_mode",
                "Display mode",
                "choice",
                on_adjust=lambda d: self._adjust_choice("display_mode", DISPLAY_MODES, d),
                value=self._display_mode_text,
            ),
            RowSpec(
                "fps_cap",
                "FPS cap",
                "choice",
                on_adjust=lambda d: self._adjust_choice("fps_cap", FPS_CAP_OPTIONS, d),
                value=self._fps_cap_text,
            ),
            RowSpec(
                "draw_distance",
                "Draw distance",
                "choice",
                on_adjust=lambda d: self._adjust_choice(
                    "draw_distance", DRAW_DISTANCE_OPTIONS, d
                ),
                value=self._draw_distance_text,
            ),
            RowSpec(
                "graphics_detail",
                "Graphics detail",
                "choice",
                on_adjust=lambda d: self._adjust_choice(
                    "graphics_detail", GRAPHICS_DETAIL_MODES, d
                ),
                value=self._graphics_detail_text,
            ),
            RowSpec(
                "renderer",
                "Renderer",
                "choice",
                on_adjust=lambda d: self._adjust_choice("renderer", RENDERER_MODES, d),
                value=self._renderer_text,
            ),
            RowSpec(
                "master_volume",
                "Master volume",
                "choice",
                on_adjust=lambda d: self._adjust_volume("master_volume", d),
                value=lambda: self._volume_text("master_volume"),
            ),
            RowSpec(
                "music_volume",
                "Music volume",
                "choice",
                on_adjust=lambda d: self._adjust_volume("music_volume", d),
                value=lambda: self._volume_text("music_volume"),
            ),
            RowSpec(
                "effects_volume",
                "Effects volume",
                "choice",
                on_adjust=lambda d: self._adjust_volume("effects_volume", d),
                value=lambda: self._volume_text("effects_volume"),
            ),
            RowSpec(
                "back",
                "Back",
                "action",
                on_activate=lambda: self._call("on_close_settings"),
            ),
        )

        self.main_screen = _MenuScreen(
            showbase,
            APP_NAME.upper(),
            f"Unofficial Vice City-inspired driving prototype   v{__version__}",
            "Up/Down: select    Enter: choose    Esc: quit",
            main_specs,
            on_click=self._click,
            title_z=0.50,
            subtitle_z=0.31,
            start_z=0.05,
            spacing=0.16,
            title_scale=0.14,
        )
        self.pause_screen = _MenuScreen(
            showbase,
            "PAUSED",
            "The game is frozen.",
            "Up/Down: select    Enter: choose    Esc: resume",
            pause_specs,
            on_click=self._click,
            title_z=0.50,
            subtitle_z=0.32,
            start_z=0.10,
            spacing=0.15,
            title_scale=0.12,
        )
        self.settings_screen = _MenuScreen(
            showbase,
            "SETTINGS",
            "Changes apply at once and are saved.",
            "Up/Down: select    Left/Right: change    Enter: choose    Esc: back",
            settings_specs,
            on_click=self._click,
            title_z=0.66,
            subtitle_z=0.55,
            start_z=0.37,
            spacing=0.115,
            title_scale=0.10,
        )
        self._screens = {
            MENU: self.main_screen,
            PAUSED: self.pause_screen,
            SETTINGS: self.settings_screen,
        }
        self._active: str | None = None
        self.hide_all()

    @property
    def visible(self) -> str | None:
        """State name of the screen on view, or None while driving."""
        return self._active

    def show(self, state: str) -> None:
        self.hide_all()
        screen = self._screens.get(state)
        if screen is not None:
            self._active = state
            screen.show()

    def hide_all(self) -> None:
        for screen in self._screens.values():
            screen.hide()
        self._active = None

    def refresh(self) -> None:
        for screen in self._screens.values():
            screen.refresh()

    def handle_key(self, key: str) -> bool:
        if self._active is None:
            return False
        return self._screens[self._active].handle_key(key)

    def destroy(self) -> None:
        self._active = None
        for screen in self._screens.values():
            screen.root.destroy()

    # -- callbacks ---------------------------------------------------------

    def _call(self, name: str, *args):
        callback = self._callbacks.get(name)
        if callback is not None:
            return callback(*args)
        return None

    def _click(self) -> None:
        self._call("on_sound")

    def _open_settings(self) -> None:
        self._call("on_open_settings")

    def _change(self, changes: dict) -> None:
        self._call("on_change", changes)

    def _adjust_resolution(self, delta: int) -> None:
        settings = self._get_settings()
        target = cycle_value((settings.width, settings.height), RESOLUTION_OPTIONS, delta)
        if target != (settings.width, settings.height):
            self._change({"width": int(target[0]), "height": int(target[1])})

    def _adjust_choice(self, key: str, options: tuple, delta: int) -> None:
        settings = self._get_settings()
        target = cycle_value(getattr(settings, key), options, delta)
        if target != getattr(settings, key):
            self._change({key: target})

    def _adjust_volume(self, key: str, delta: int) -> None:
        settings = self._get_settings()
        target = step_volume(getattr(settings, key), delta)
        if target != getattr(settings, key):
            self._change({key: target})

    def _resolution_text(self) -> str:
        settings = self._get_settings()
        return f"{settings.width} x {settings.height}"

    def _display_mode_text(self) -> str:
        return DISPLAY_MODE_LABELS.get(self._get_settings().display_mode, "Windowed")

    def _fps_cap_text(self) -> str:
        cap = self._get_settings().fps_cap
        return "Uncapped" if cap == 0 else f"{cap} FPS"

    def _draw_distance_text(self) -> str:
        return f"{self._get_settings().draw_distance:.0f} m"

    def _graphics_detail_text(self) -> str:
        return GRAPHICS_DETAIL_LABELS.get(self._get_settings().graphics_detail, "Medium")

    def _renderer_text(self) -> str:
        return RENDERER_LABELS.get(self._get_settings().renderer, "Auto")

    def _volume_text(self, key: str) -> str:
        return f"{int(round(getattr(self._get_settings(), key) * 100))}%"
