"""Small north-up minimap: roads near the car, dots for traffic and people, and a target.

The map is built once from DirectFrames and updated in place, so no nodes are
added or removed while driving. World x maps to screen x and world y maps to
screen up. The player dot stays at the centre, and a short nose shows the car
heading.
"""

from __future__ import annotations

import math

from direct.gui.DirectGui import DirectFrame
from direct.gui.OnscreenText import OnscreenText
from panda3d.core import PGFrameStyle, TextNode

from ..traffic.road_graph import ROAD_HALF_WIDTH, ROAD_SPACING

# Flat frames only draw when the relief is TFlat; relief=None draws no frame at all.
FLAT = PGFrameStyle.TFlat
MAP_CENTER = (0.78, -0.78)  # centre of the map square in aspect2d units
MAP_HALF = 0.19  # half size of the map square in aspect2d units
MAP_RANGE = 130.0  # metres from the centre to each edge
MAP_SCALE = MAP_HALF / MAP_RANGE
ROAD_LINES = 3  # road lines per axis cover the visible range
ROAD_WIDTH = max(0.018, 2.0 * ROAD_HALF_WIDTH * MAP_SCALE)
PLAYER_DOT = 0.018
PLAYER_NOSE = (0.008, 0.030)  # width, length
TRAFFIC_DOT = 0.014
MAX_TRAFFIC_DOTS = 12
PEDESTRIAN_DOT = 0.010
MAX_PEDESTRIAN_DOTS = 16
TARGET_DOT = 0.024

BACKGROUND_COLOR = (0.03, 0.04, 0.09, 0.72)
BORDER_COLOR = (0.92, 0.40, 0.62, 0.90)
ROAD_COLOR = (0.60, 0.64, 0.76, 0.80)
PLAYER_COLOR = (1.0, 0.76, 0.88, 1.0)
NOSE_COLOR = (1.0, 0.96, 0.98, 1.0)
TRAFFIC_COLOR = (1.0, 0.86, 0.42, 0.95)
PEDESTRIAN_COLOR = (0.45, 0.95, 0.95, 0.95)
TARGET_PICKUP_COLOR = (1.0, 0.86, 0.25, 1.0)
TARGET_DROPOFF_COLOR = (1.0, 0.35, 0.68, 1.0)
NORTH_COLOR = (0.86, 0.90, 1.0, 0.90)


def _frame(parent, frame_color, frame_size, pos=(0.0, 0.0)):
    """Make one flat colored rectangle in the 2D map plane."""
    return DirectFrame(
        parent=parent,
        frameColor=frame_color,
        frameSize=frame_size,
        pos=(pos[0], 0.02, pos[1]),
        relief=FLAT,
    )


class Minimap:
    """Minimap panel in the bottom-right corner of the screen."""

    def __init__(
        self,
        showbase,
        max_traffic_dots: int = MAX_TRAFFIC_DOTS,
        max_pedestrian_dots: int = MAX_PEDESTRIAN_DOTS,
    ) -> None:
        self.root = DirectFrame(
            parent=showbase.aspect2d,
            frameColor=(0.0, 0.0, 0.0, 0.0),
            frameSize=(0.0, 0.0, 0.0, 0.0),
            pos=(MAP_CENTER[0], 0.0, MAP_CENTER[1]),
            relief=FLAT,
        )
        # Border is slightly larger than the background, so it shows as an edge.
        edge = MAP_HALF + 0.008
        _frame(self.root, BORDER_COLOR, (-edge, edge, -edge, edge))
        _frame(self.root, BACKGROUND_COLOR, (-MAP_HALF, MAP_HALF, -MAP_HALF, MAP_HALF))

        self.vertical_lines = [
            _frame(
                self.root,
                ROAD_COLOR,
                (-ROAD_WIDTH / 2.0, ROAD_WIDTH / 2.0, -MAP_HALF, MAP_HALF),
            )
            for _ in range(ROAD_LINES)
        ]
        self.horizontal_lines = [
            _frame(
                self.root,
                ROAD_COLOR,
                (-MAP_HALF, MAP_HALF, -ROAD_WIDTH / 2.0, ROAD_WIDTH / 2.0),
            )
            for _ in range(ROAD_LINES)
        ]
        self.traffic_dots = [
            _frame(
                self.root,
                TRAFFIC_COLOR,
                (-TRAFFIC_DOT, TRAFFIC_DOT, -TRAFFIC_DOT, TRAFFIC_DOT),
            )
            for _ in range(max_traffic_dots)
        ]
        for dot in self.traffic_dots:
            dot.hide()
        self.pedestrian_dots = [
            _frame(
                self.root,
                PEDESTRIAN_COLOR,
                (-PEDESTRIAN_DOT, PEDESTRIAN_DOT, -PEDESTRIAN_DOT, PEDESTRIAN_DOT),
            )
            for _ in range(max_pedestrian_dots)
        ]
        for dot in self.pedestrian_dots:
            dot.hide()

        # Mission target: a larger dot that stays at the map edge when far away.
        self.target_dot = _frame(
            self.root,
            TARGET_PICKUP_COLOR,
            (-TARGET_DOT, TARGET_DOT, -TARGET_DOT, TARGET_DOT),
        )
        self.target_dot.hide()

        # Player marker: a square dot with a short nose, turned to the heading.
        self.player_marker = DirectFrame(
            parent=self.root,
            frameColor=(0.0, 0.0, 0.0, 0.0),
            frameSize=(0.0, 0.0, 0.0, 0.0),
            pos=(0.0, 0.03, 0.0),
            relief=FLAT,
        )
        _frame(
            self.player_marker,
            NOSE_COLOR,
            (-PLAYER_NOSE[0] / 2.0, PLAYER_NOSE[0] / 2.0, 0.012, 0.012 + PLAYER_NOSE[1]),
        )
        _frame(
            self.player_marker,
            PLAYER_COLOR,
            (-PLAYER_DOT, PLAYER_DOT, -PLAYER_DOT, PLAYER_DOT),
        )
        OnscreenText(
            text="N",
            pos=(0.0, MAP_HALF - 0.048),
            scale=0.038,
            fg=NORTH_COLOR,
            shadow=(0.0, 0.0, 0.0, 0.7),
            align=TextNode.ACenter,
            parent=self.root,
        )

    def set_visible(self, visible: bool) -> None:
        if visible:
            self.root.show()
        else:
            self.root.hide()

    def _place_dots(self, dots, items, px: float, py: float, half_size: float) -> None:
        """Put each item on the map inside its square, or hide unused dots."""
        limit = MAP_HALF - half_size
        entries = list(items)
        for index, dot in enumerate(dots):
            if index >= len(entries):
                dot.hide()
                continue
            item = entries[index]
            dx = (float(item.x) - px) * MAP_SCALE
            dy = (float(item.y) - py) * MAP_SCALE
            if abs(dx) <= limit and abs(dy) <= limit:
                dot.setPos(dx, 0.0, dy)
                dot.show()
            else:
                dot.hide()

    def _place_target(self, target, px: float, py: float) -> None:
        """Show the mission target dot, clamped to the map edge when it is far."""
        if target is None:
            self.target_dot.hide()
            return
        tx, ty, kind = target
        dx = (float(tx) - px) * MAP_SCALE
        dy = (float(ty) - py) * MAP_SCALE
        limit = MAP_HALF - TARGET_DOT
        biggest = max(abs(dx), abs(dy))
        if biggest > limit:
            squeeze = limit / biggest
            dx *= squeeze
            dy *= squeeze
        color = TARGET_PICKUP_COLOR if kind == "pickup" else TARGET_DROPOFF_COLOR
        self.target_dot["frameColor"] = color
        self.target_dot.setPos(dx, 0.03, dy)
        self.target_dot.show()

    def update(
        self,
        position,
        heading_deg: float = 0.0,
        traffic_cars=(),
        pedestrians=(),
        target=None,
    ) -> None:
        """Redraw the road grid, dots, mission target, and player heading."""
        px, py = float(position[0]), float(position[1])

        for lines, car_coord, is_vertical in (
            (self.vertical_lines, px, True),
            (self.horizontal_lines, py, False),
        ):
            base = math.floor(car_coord / ROAD_SPACING) * ROAD_SPACING
            for index, line in enumerate(lines):
                road = base + (index - 1) * ROAD_SPACING
                rel = (road - car_coord) * MAP_SCALE
                visible = abs(rel) <= MAP_HALF - ROAD_WIDTH
                if visible:
                    if is_vertical:
                        line.setPos(rel, 0.0, 0.0)
                    else:
                        line.setPos(0.0, 0.0, rel)
                    line.show()
                else:
                    line.hide()

        self._place_dots(self.traffic_dots, traffic_cars, px, py, TRAFFIC_DOT)
        self._place_dots(self.pedestrian_dots, pedestrians, px, py, PEDESTRIAN_DOT)
        self._place_target(target, px, py)

        self.player_marker.setR(-float(heading_deg))
