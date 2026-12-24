"""2D overlay: status, mission, radio, speed, controls bar, and minimap.

Panels are flat DirectFrames (PGFrameStyle.TFlat) with a thin pink border and
a gold side strip, matching the minimap. `fps_text` is updated by the FPS
counter task; the game loop updates the other lines.
"""

from __future__ import annotations

from direct.gui.DirectGui import DirectFrame
from direct.gui.OnscreenText import OnscreenText
from panda3d.core import PGFrameStyle, TextNode

from .. import APP_NAME, __version__
from ..vehicle.car import speed_kmh
from .minimap import BACKGROUND_COLOR, BORDER_COLOR, MAP_CENTER, MAP_HALF, Minimap

CONTROLS_LINE = (
    "W/S: throttle & brake   A/D: steer   Space: handbrake   R: reset   "
    "M: delivery   N: radio   Esc: pause"
)

FLAT = PGFrameStyle.TFlat
PANEL_BG = BACKGROUND_COLOR
PANEL_BORDER = BORDER_COLOR
ACCENT_COLOR = (1.0, 0.80, 0.44, 0.95)
TITLE_COLOR = (1.0, 0.78, 0.88, 1.0)
TEXT_COLOR = (0.94, 0.95, 1.0, 1.0)
WORLD_COLOR = (0.80, 0.90, 1.0, 1.0)
DIM_COLOR = (0.66, 0.70, 0.86, 1.0)
FPS_COLOR = (0.72, 1.0, 0.80, 1.0)
GOLD_COLOR = (1.0, 0.92, 0.72, 1.0)
CYAN_COLOR = (0.72, 0.96, 0.96, 1.0)
LAVENDER_COLOR = (0.82, 0.80, 1.0, 1.0)
SHADOW = (0.0, 0.0, 0.0, 0.7)
BORDER = 0.005

# Layout in aspect2d units. The left edge follows the window aspect ratio, so
# the panels stay on screen at 16:9, 16:10, and 4:3.
SIDE_MARGIN = 0.04
PANEL_WIDTH = 1.36
SPEED_PANEL_WIDTH = 0.74
INFO_PANEL_Z = (0.725, 0.985)
MISSION_PANEL_Z = (0.445, 0.700)
SPEED_PANEL_Z = (-0.905, -0.595)
CONTROLS_BAR_Z = (-0.987, -0.923)
MAX_CONTROLS_SCALE = 0.030
MIN_CONTROLS_SCALE = 0.016
WORST_CASE_MISSION = "Delivery: drop off   Time: 60 s   Cash: $999   Best: $9999"
WORST_CASE_FPS = "FPS: 120   frame: 8.3 ms"


def text_width(text: str, scale: float) -> float:
    """Width of one line of default-font text in aspect2d units."""
    node = TextNode("hud-measure")
    node.setText(text)
    return node.getWidth() * scale


class Hud:
    """Panels and text for driving. `fps_text` is updated by the FPS counter task."""

    def __init__(self, showbase) -> None:
        aspect = max(float(showbase.getAspectRatio()), 1.2)
        left = -aspect + SIDE_MARGIN
        right = left + PANEL_WIDTH
        speed_right = left + SPEED_PANEL_WIDTH
        self._nodes: list = []
        self.panel_frames: list[DirectFrame] = []

        def add(node):
            self._nodes.append(node)
            return node

        def panel(x0: float, x1: float, z0: float, z1: float) -> None:
            add(
                DirectFrame(
                    parent=showbase.aspect2d,
                    frameColor=PANEL_BORDER,
                    frameSize=(x0 - BORDER, x1 + BORDER, z0 - BORDER, z1 + BORDER),
                    relief=FLAT,
                )
            )
            add(
                DirectFrame(
                    parent=showbase.aspect2d,
                    frameColor=PANEL_BG,
                    frameSize=(x0, x1, z0, z1),
                    relief=FLAT,
                )
            )
            self.panel_frames.append(
                add(
                    DirectFrame(
                        parent=showbase.aspect2d,
                        frameColor=ACCENT_COLOR,
                        frameSize=(x0 + 0.012, x0 + 0.020, z0 + 0.030, z1 - 0.030),
                        relief=FLAT,
                    )
                )
            )

        def text(value, x, z, scale, color, align=TextNode.ALeft):
            return add(
                OnscreenText(
                    text=value,
                    pos=(x, z),
                    scale=scale,
                    fg=color,
                    align=align,
                    shadow=SHADOW,
                    parent=showbase.aspect2d,
                )
            )

        # Top-left status panel.
        panel(left, right, *INFO_PANEL_Z)
        self.title_text = text(
            f"{APP_NAME.upper()}  v{__version__}", left + 0.045, 0.945, 0.042, TITLE_COLOR
        )
        self.fps_text = text(
            "FPS: --", right - 0.025, 0.945, 0.040, FPS_COLOR, align=TextNode.ARight
        )
        self.world_text = text("Chunks: --", left + 0.045, 0.887, 0.028, WORLD_COLOR)
        self.traffic_text = text("Traffic: -- cars", left + 0.045, 0.830, 0.034, GOLD_COLOR)
        self.pedestrian_text = text("Pedestrians: --", left + 0.045, 0.770, 0.034, CYAN_COLOR)

        # Delivery and radio panel.
        panel(left, right, *MISSION_PANEL_Z)
        self.mission_text = text(
            "Delivery: press M to start   Best: $0", left + 0.045, 0.632, 0.034, GOLD_COLOR
        )
        self.radio_text = text("Radio: --", left + 0.045, 0.528, 0.034, LAVENDER_COLOR)

        # Speed panel in the bottom-left corner.
        panel(left, speed_right, *SPEED_PANEL_Z)
        text("SPEED", left + 0.045, -0.648, 0.028, DIM_COLOR)
        self.speed_text = text("0 km/h", left + 0.045, -0.805, 0.14, TEXT_COLOR)

        # Controls strip at the bottom, between the speed panel and the minimap.
        minimap_left = MAP_CENTER[0] - MAP_HALF - 0.008
        bar_x0 = speed_right + 0.02
        bar_x1 = minimap_left - 0.02
        bar_z0, bar_z1 = CONTROLS_BAR_Z
        self.controls_bar_width = bar_x1 - bar_x0
        add(
            DirectFrame(
                parent=showbase.aspect2d,
                frameColor=PANEL_BORDER,
                frameSize=(bar_x0 - BORDER, bar_x1 + BORDER, bar_z0 - BORDER, bar_z1 + BORDER),
                relief=FLAT,
            )
        )
        add(
            DirectFrame(
                parent=showbase.aspect2d,
                frameColor=PANEL_BG,
                frameSize=(bar_x0, bar_x1, bar_z0, bar_z1),
                relief=FLAT,
            )
        )
        raw_width = max(text_width(CONTROLS_LINE, 1.0), 1e-6)
        self.controls_scale = min(
            MAX_CONTROLS_SCALE,
            max(MIN_CONTROLS_SCALE, (self.controls_bar_width - 0.06) / raw_width),
        )
        self.controls_text = text(
            CONTROLS_LINE,
            (bar_x0 + bar_x1) / 2.0,
            (bar_z0 + bar_z1) / 2.0 - 0.010,
            self.controls_scale,
            TEXT_COLOR,
            align=TextNode.ACenter,
        )

        self.minimap = Minimap(showbase)

    def set_visible(self, visible: bool) -> None:
        """Show the HUD while driving and hide it behind the menu screens."""
        for node in self._nodes:
            if visible:
                node.show()
            else:
                node.hide()
        self.minimap.set_visible(visible)

    def set_map(
        self,
        position,
        heading_deg: float = 0.0,
        traffic_cars=(),
        pedestrians=(),
        target=None,
    ) -> None:
        """Update the minimap roads, dots, mission target, and player heading."""
        self.minimap.update(position, heading_deg, traffic_cars, pedestrians, target)

    def set_mission_text(self, text: str) -> None:
        """Show the delivery run line."""
        self.mission_text.setText(text)

    def set_radio_text(self, text: str) -> None:
        """Show the current radio station line."""
        self.radio_text.setText(text)

    def set_speed(self, speed_ms: float) -> None:
        """Show the absolute speed in km/h."""
        self.speed_text.setText(f"{speed_kmh(speed_ms):.0f} km/h")

    def set_traffic_count(self, count: int) -> None:
        """Show the number of traffic cars in the world."""
        self.traffic_text.setText(f"Traffic: {count} cars")

    def set_pedestrian_count(self, count: int) -> None:
        """Show the number of pedestrians in the world."""
        self.pedestrian_text.setText(f"Pedestrians: {count}")

    def set_world_stats(self, stats) -> None:
        """Show chunk streaming counts, LOD tiles, buildings, and the car's chunk."""
        ci, cj = stats.center_chunk
        self.world_text.setText(
            f"Chunks {stats.loaded} ({stats.near} near, {stats.far} far, {stats.hidden} culled)"
            f" | LOD {stats.lod_visible} | Bldgs {stats.buildings} | cell ({ci},{cj})"
        )
