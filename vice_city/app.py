"""Application shell for stage 1 (M0): open a window and show the stage card."""

from __future__ import annotations

from direct.gui.OnscreenText import OnscreenText
from direct.showbase.ShowBase import ShowBase
from panda3d.core import TextNode, WindowProperties

from . import APP_NAME, __stage__, __version__
from .settings import Settings, load_settings


class GameApp(ShowBase):
    """Panda3D application. Stage 1 only opens a window with a stage card."""

    def __init__(self, settings: Settings, self_test: bool = False) -> None:
        super().__init__(windowType="none" if self_test else "onscreen")
        self.settings = settings
        self._self_test = self_test

        if self_test:
            return

        self._apply_window_settings()
        self.setBackgroundColor(0.04, 0.05, 0.10, 1.0)
        self._build_stage_card()
        self.accept("escape", self.userExit)

    def _apply_window_settings(self) -> None:
        props = WindowProperties()
        props.setTitle(f"{APP_NAME} v{__version__}")
        if self.settings.width > 0 and self.settings.height > 0:
            props.setSize(self.settings.width, self.settings.height)
        if self.settings.fullscreen:
            props.setFullscreen(True)
        self.win.requestProperties(props)

    def _build_stage_card(self) -> None:
        font_args = {"align": TextNode.ACenter, "shadow": (0, 0, 0, 0.6)}
        OnscreenText(
            text=f"{APP_NAME}  v{__version__}",
            pos=(0, 0.20),
            scale=0.11,
            fg=(1.0, 0.45, 0.65, 1.0),
            **font_args,
        )
        OnscreenText(
            text=__stage__,
            pos=(0, 0.04),
            scale=0.065,
            fg=(0.85, 0.92, 1.0, 1.0),
            **font_args,
        )
        OnscreenText(
            text="The game window works. Driving and the city come in the next stages.",
            pos=(0, -0.08),
            scale=0.05,
            fg=(0.75, 0.80, 0.90, 1.0),
            **font_args,
        )
        OnscreenText(
            text="Press Esc or close the window to quit.",
            pos=(0, -0.90),
            scale=0.045,
            fg=(0.60, 0.65, 0.75, 1.0),
            **font_args,
        )


def run(self_test: bool = False) -> int:
    """Start the application and return a process exit code."""
    app = GameApp(load_settings(), self_test=self_test)
    if self_test:
        try:
            app.taskMgr.step()
        finally:
            app.destroy()
        return 0
    app.run()
    return 0
