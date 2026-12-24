"""2D overlay: title line, controls, FPS, world counts, mission, radio, speed, and map."""

from __future__ import annotations

from direct.gui.OnscreenText import OnscreenText
from panda3d.core import TextNode

from .. import APP_NAME, __stage__, __version__
from ..vehicle.car import speed_kmh
from .minimap import Minimap

CONTROLS_LINE = (
    "W/S or Up/Down: throttle and brake/reverse    A/D or Left/Right: steer    "
    "Space: handbrake    R: reset    M: delivery    N: radio    Esc: pause"
)


class Hud:
    """Text overlay. `fps_text` is updated by the FPS counter task."""

    def __init__(self, showbase) -> None:
        font_args = {"align": TextNode.ALeft, "shadow": (0, 0, 0, 0.6)}
        self._nodes = []
        self._nodes.append(
            OnscreenText(
                text=f"{APP_NAME} v{__version__} - {__stage__}",
                pos=(0.04, -0.05),
                scale=0.042,
                fg=(1.0, 0.80, 0.88, 1.0),
                parent=showbase.a2dTopLeft,
                **font_args,
            )
        )
        self._nodes.append(
            OnscreenText(
                text=CONTROLS_LINE,
                pos=(0.04, -0.105),
                scale=0.030,
                fg=(0.90, 0.94, 1.0, 1.0),
                parent=showbase.a2dTopLeft,
                **font_args,
            )
        )
        self.fps_text = OnscreenText(
            text="FPS: --",
            pos=(0.04, -0.165),
            scale=0.050,
            fg=(0.75, 1.0, 0.80, 1.0),
            parent=showbase.a2dTopLeft,
            **font_args,
        )
        self._nodes.append(self.fps_text)
        self.world_text = OnscreenText(
            text="Chunks: --",
            pos=(0.04, -0.222),
            scale=0.040,
            fg=(0.80, 0.90, 1.0, 1.0),
            parent=showbase.a2dTopLeft,
            **font_args,
        )
        self._nodes.append(self.world_text)
        self.traffic_text = OnscreenText(
            text="Traffic: -- cars",
            pos=(0.04, -0.279),
            scale=0.040,
            fg=(1.0, 0.92, 0.72, 1.0),
            parent=showbase.a2dTopLeft,
            **font_args,
        )
        self._nodes.append(self.traffic_text)
        self.pedestrian_text = OnscreenText(
            text="Pedestrians: --",
            pos=(0.04, -0.336),
            scale=0.040,
            fg=(0.72, 0.96, 0.96, 1.0),
            parent=showbase.a2dTopLeft,
            **font_args,
        )
        self._nodes.append(self.pedestrian_text)
        self.mission_text = OnscreenText(
            text="Delivery: press M to start   Best: $0",
            pos=(0.04, -0.393),
            scale=0.040,
            fg=(1.0, 0.92, 0.72, 1.0),
            parent=showbase.a2dTopLeft,
            **font_args,
        )
        self._nodes.append(self.mission_text)
        self.radio_text = OnscreenText(
            text="Radio: --",
            pos=(0.04, -0.450),
            scale=0.040,
            fg=(0.80, 0.78, 1.0, 1.0),
            parent=showbase.a2dTopLeft,
            **font_args,
        )
        self._nodes.append(self.radio_text)
        self.speed_text = OnscreenText(
            text="0 km/h",
            pos=(0.06, 0.08),
            scale=0.11,
            fg=(1.0, 1.0, 1.0, 1.0),
            shadow=(0, 0, 0, 0.6),
            align=TextNode.ALeft,
            parent=showbase.a2dBottomLeft,
        )
        self._nodes.append(self.speed_text)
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
        """Show chunk streaming counts, LOD tiles, and the car's current chunk."""
        ci, cj = stats.center_chunk
        self.world_text.setText(
            f"Chunks: {stats.loaded} ({stats.near} near / {stats.far} far, "
            f"{stats.hidden} culled)   LOD: {stats.lod_visible} tiles   "
            f"Buildings: {stats.buildings}   chunk ({ci}, {cj})"
        )
