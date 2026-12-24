"""Full-screen loading screen shown while the world is built at startup.

The app shows it before the heavy build starts, updates the progress bar and
stage line after each build step, and draws one frame after each update so the
window shows real progress instead of a frozen blank window. All panels use
PGFrameStyle.TFlat, because `relief=None` draws no frame at all in Panda3D.
"""

from __future__ import annotations

import math

from direct.gui.DirectGui import DirectFrame
from direct.gui.OnscreenText import OnscreenText
from panda3d.core import PGFrameStyle, TextNode

from .. import APP_NAME, __stage__, __version__

FLAT = PGFrameStyle.TFlat

INITIAL_LOADING_STAGE = "Starting the game engine"

LOADING_TIPS = (
    "Press M to start a delivery run. The timer stops while the game is paused.",
    "Press N to switch between Vice FM and Neon 84.",
    "Raise Graphics detail for a longer skyline. Lower it for a faster frame rate.",
    "Press R to put the car back on the road when it gets stuck.",
    "The handbrake (Space) helps the car turn tight corners.",
    "Yellow dots on the map are traffic cars. Cyan dots are people.",
)

BACKDROP_COLOR = (0.025, 0.018, 0.06, 1.0)
BAND_TOP_COLOR = (0.07, 0.03, 0.15, 1.0)
BAND_BOTTOM_COLOR = (0.16, 0.05, 0.16, 1.0)
HORIZON_COLOR = (1.0, 0.42, 0.55, 0.55)
GOLD_COLOR = (1.0, 0.80, 0.44, 0.95)
TITLE_COLOR = (1.0, 0.78, 0.88, 1.0)
SUBTITLE_COLOR = (0.86, 0.90, 1.0, 1.0)
STAGE_COLOR = (0.96, 0.95, 1.0, 1.0)
PERCENT_COLOR = (1.0, 0.86, 0.55, 1.0)
TIP_COLOR = (0.74, 0.80, 0.95, 1.0)
DIM_COLOR = (0.55, 0.55, 0.72, 1.0)
BAR_EDGE_COLOR = (0.92, 0.40, 0.62, 0.95)
BAR_BACK_COLOR = (0.08, 0.06, 0.16, 1.0)
BAR_FILL_COLOR = (1.0, 0.38, 0.62, 1.0)
SHADOW = (0.0, 0.0, 0.0, 0.7)

BAR_HALF_WIDTH = 0.62
BAR_HALF_HEIGHT = 0.022
BAR_FILL_WIDTH = 2.0 * BAR_HALF_WIDTH
BAR_Z = -0.26
CAP_HALF = 0.007
MIN_CAP_WIDTH = 0.02  # the gold cap hides when the pink fill is shorter than this
TITLE_SCALE = 0.20
TIP_SCALE = 0.038
FOOTER_SCALE = 0.028


class LoadingScreen:
    """Opaque startup screen with title, progress bar, stage line, and a tip."""

    def __init__(self, showbase) -> None:
        self.fraction = 0.0
        self.stage = INITIAL_LOADING_STAGE
        self.tip_index = 0
        self._frames: list[DirectFrame] = []
        self.root = DirectFrame(
            parent=showbase.aspect2d,
            frameColor=BACKDROP_COLOR,
            frameSize=(-2.4, 2.4, -1.4, 1.4),
            relief=FLAT,
        )
        # Sunset bands: a dark top bar with a gold line, and a horizon at the bottom.
        self._frame(BAND_TOP_COLOR, (-2.4, 2.4, 0.955, 1.4))
        self._frame(GOLD_COLOR, (-2.4, 2.4, 0.949, 0.955))
        self._frame(BAND_BOTTOM_COLOR, (-2.4, 2.4, -1.4, -0.725))
        self._frame(HORIZON_COLOR, (-2.4, 2.4, -0.725, -0.69))
        self._frame(GOLD_COLOR, (-2.4, 2.4, -0.737, -0.729))

        OnscreenText(
            text=APP_NAME.upper(),
            pos=(0.0, 0.44),
            scale=TITLE_SCALE,
            fg=TITLE_COLOR,
            align=TextNode.ACenter,
            shadow=SHADOW,
            parent=self.root,
        )
        self._frame(GOLD_COLOR, (-0.30, 0.30, 0.280, 0.290))
        OnscreenText(
            text=f"Unofficial Vice City-inspired driving game   v{__version__}",
            pos=(0.0, 0.20),
            scale=0.045,
            fg=SUBTITLE_COLOR,
            align=TextNode.ACenter,
            shadow=SHADOW,
            parent=self.root,
        )

        self.stage_text = OnscreenText(
            text=INITIAL_LOADING_STAGE,
            pos=(-BAR_HALF_WIDTH, BAR_Z + 0.062),
            scale=0.044,
            fg=STAGE_COLOR,
            align=TextNode.ALeft,
            shadow=SHADOW,
            parent=self.root,
        )
        self.percent_text = OnscreenText(
            text="0%",
            pos=(BAR_HALF_WIDTH, BAR_Z + 0.062),
            scale=0.050,
            fg=PERCENT_COLOR,
            align=TextNode.ARight,
            shadow=SHADOW,
            parent=self.root,
        )

        # Progress bar: pink edge, dark track, pink fill, and a gold leading cap.
        self._frame(
            BAR_EDGE_COLOR,
            (-BAR_HALF_WIDTH - 0.008, BAR_HALF_WIDTH + 0.008, BAR_Z - 0.030, BAR_Z + 0.030),
        )
        self._frame(
            BAR_BACK_COLOR,
            (-BAR_HALF_WIDTH, BAR_HALF_WIDTH, BAR_Z - BAR_HALF_HEIGHT, BAR_Z + BAR_HALF_HEIGHT),
        )
        self.fill = self._frame(
            BAR_FILL_COLOR,
            (-BAR_HALF_WIDTH, -BAR_HALF_WIDTH, BAR_Z - BAR_HALF_HEIGHT, BAR_Z + BAR_HALF_HEIGHT),
        )
        self.fill_cap = self._frame(
            GOLD_COLOR,
            (-BAR_HALF_WIDTH, -BAR_HALF_WIDTH, BAR_Z - BAR_HALF_HEIGHT, BAR_Z + BAR_HALF_HEIGHT),
        )
        self.fill_cap.hide()

        self.tip_text = OnscreenText(
            text=f"TIP  {LOADING_TIPS[0]}",
            pos=(0.0, -0.47),
            scale=TIP_SCALE,
            fg=TIP_COLOR,
            align=TextNode.ACenter,
            shadow=SHADOW,
            parent=self.root,
        )
        OnscreenText(
            text=__stage__,
            pos=(0.0, -0.88),
            scale=FOOTER_SCALE,
            fg=DIM_COLOR,
            align=TextNode.ACenter,
            parent=self.root,
        )

    def _frame(self, color, frame_size) -> DirectFrame:
        frame = DirectFrame(
            parent=self.root,
            frameColor=color,
            frameSize=frame_size,
            relief=FLAT,
        )
        self._frames.append(frame)
        return frame

    @property
    def visible(self) -> bool:
        return not self.root.isHidden()

    @property
    def fill_width(self) -> float:
        """Width of the pink fill in aspect2d units (0 to BAR_FILL_WIDTH)."""
        left, right = self.fill["frameSize"][0], self.fill["frameSize"][1]
        return right - left

    def set_progress(self, fraction: float, stage: str | None = None) -> None:
        """Set the bar fill, percent line, and (when it changes) the stage and tip."""
        try:
            value = float(fraction)
        except (TypeError, ValueError):
            value = 0.0
        if not math.isfinite(value):
            value = 0.0
        value = min(1.0, max(0.0, value))
        self.fraction = value
        width = BAR_FILL_WIDTH * value
        x0 = -BAR_HALF_WIDTH
        self.fill["frameSize"] = (
            x0,
            x0 + width,
            BAR_Z - BAR_HALF_HEIGHT,
            BAR_Z + BAR_HALF_HEIGHT,
        )
        if width >= MIN_CAP_WIDTH:
            cap_x1 = x0 + width
            cap_x0 = max(x0, cap_x1 - 2.0 * CAP_HALF)
            self.fill_cap["frameSize"] = (
                cap_x0,
                cap_x1,
                BAR_Z - BAR_HALF_HEIGHT,
                BAR_Z + BAR_HALF_HEIGHT,
            )
            self.fill_cap.show()
        else:
            self.fill_cap.hide()
        self.percent_text.setText(f"{int(round(value * 100.0))}%")
        if stage is not None and stage != self.stage:
            self.stage = stage
            self.stage_text.setText(stage)
            self.tip_index = (self.tip_index + 1) % len(LOADING_TIPS)
            self.tip_text.setText(f"TIP  {LOADING_TIPS[self.tip_index]}")

    def show(self) -> None:
        self.root.show()

    def hide(self) -> None:
        self.root.hide()

    def bring_to_front(self) -> None:
        """Draw above UI nodes that were created after this screen."""
        parent = self.root.getParent()
        if parent is not None and not parent.isEmpty():
            self.root.detachNode()
            self.root.reparentTo(parent)

    def destroy(self) -> None:
        for frame in self._frames:
            if not frame.isEmpty():
                frame.destroy()
        if not self.root.isEmpty():
            self.root.destroy()
