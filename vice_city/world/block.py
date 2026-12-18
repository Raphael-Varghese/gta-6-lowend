"""Stage 4 (M3): one hand-built city block with collision.

Layout (metres, Z up, +Y north):

- Main road along Y: x in [-6, 6], y in [-70, 80].
- Cross road along X at y in [34,46], x in [-50, 50].
- Sidewalks 3.5 m wide and 0.15 m high along both roads.
- Eight buildings behind the sidewalks, with window bands on road-facing sides.
- Twenty lamp posts along the sidewalks.

The road top is at z = 0, the same height as the Bullet ground plane. All
walls, sidewalks, and lamp poles get static Bullet box colliders.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from panda3d.bullet import BulletBoxShape, BulletRigidBodyNode, BulletWorld
from panda3d.core import NodePath, TransformState, Vec3

from ..render.shapes import make_boxes

# -- colours ---------------------------------------------------------------

ROAD_COLOR = (0.15, 0.16, 0.18, 1.0)
LINE_COLOR = (0.92, 0.88, 0.55, 1.0)
SIDEWALK_COLOR = (0.55, 0.55, 0.58, 1.0)
WINDOW_COLOR = (0.18, 0.28, 0.40, 1.0)
LAMP_POLE_COLOR = (0.22, 0.24, 0.28, 1.0)
LAMP_HEAD_COLOR = (1.0, 0.90, 0.58, 1.0)

# -- layout ----------------------------------------------------------------

MAIN_ROAD_X = (-6.0, 6.0)
MAIN_ROAD_Y = (-70.0, 80.0)
CROSS_ROAD_X = (-50.0, 50.0)
CROSS_ROAD_Y = (34.0, 46.0)
SIDEWALK_WIDTH = 3.5
SIDEWALK_HEIGHT = 0.15
ROAD_THICKNESS = 0.05

# Sidewalks: (center x, center y, size x, size y). Top at SIDEWALK_HEIGHT.
SIDEWALKS: list[tuple[float, float, float, float]] = [
    # Along the main road, south of the cross road.
    (-7.75, -18.0, SIDEWALK_WIDTH, 104.0),
    (7.75, -18.0, SIDEWALK_WIDTH, 104.0),
    # Along the main road, north of the cross road.
    (-7.75, 63.0, SIDEWALK_WIDTH, 34.0),
    (7.75, 63.0, SIDEWALK_WIDTH, 34.0),
    # Along the cross road, west and east of the main road.
    (-29.75, 32.25, 40.5, SIDEWALK_WIDTH),
    (29.75, 32.25, 40.5, SIDEWALK_WIDTH),
    (-29.75, 47.75, 40.5, SIDEWALK_WIDTH),
    (29.75, 47.75, 40.5, SIDEWALK_WIDTH),
]


@dataclass(frozen=True)
class Building:
    name: str
    center: tuple[float, float]
    size: tuple[float, float, float]  # width x, depth y, height z
    wall: tuple[float, float, float, float]
    facades: tuple[str, ...]  # sides with window bands: north, south, east, west


BUILDINGS: list[Building] = [
    # West side of the main road (x from -27.5 to -9.5), windows face east.
    Building("bldg_west_pink", (-18.5, -48.0), (18.0, 24.0, 18.0), (0.93, 0.55, 0.60, 1.0), ("east",)),
    Building("bldg_west_amber", (-18.5, -18.0), (18.0, 24.0, 26.0), (0.98, 0.78, 0.45, 1.0), ("east",)),
    Building("bldg_west_teal", (-18.5, 10.0), (18.0, 24.0, 14.0), (0.45, 0.75, 0.72, 1.0), ("east",)),
    Building("bldg_west_lavender", (-18.5, 63.0), (18.0, 27.0, 30.0), (0.62, 0.55, 0.80, 1.0), ("east", "south")),
    # East side of the main road (x from 9.5 to 27.5), windows face west.
    Building("bldg_east_coral", (18.5, -44.0), (18.0, 28.0, 15.0), (0.95, 0.68, 0.52, 1.0), ("west",)),
    Building("bldg_east_mint", (18.5, -14.0), (18.0, 28.0, 22.0), (0.80, 0.86, 0.72, 1.0), ("west",)),
    Building("bldg_east_cream", (18.5, 13.0), (18.0, 28.0, 34.0), (0.90, 0.86, 0.80, 1.0), ("west",)),
    Building("bldg_east_rose", (18.5, 63.0), (18.0, 27.0, 20.0), (0.85, 0.45, 0.55, 1.0), ("west", "south")),
]

# Lamp posts: (x, y, heading in degrees). The arm points toward the road.
LAMP_POSTS: list[tuple[float, float, float]] = []
for _y in (-56.0, -32.0, -8.0, 16.0, 54.0, 74.0):
    LAMP_POSTS.append((-6.4, _y, -90.0))  # west sidewalk, arm to +X
    LAMP_POSTS.append((6.4, _y, 90.0))  # east sidewalk, arm to -X
for _x in (-38.0, -21.0, 21.0, 38.0):
    LAMP_POSTS.append((_x, 32.9, 0.0))  # south side of the cross road, arm to +Y
    LAMP_POSTS.append((_x, 47.1, 180.0))  # north side, arm to -Y

POLE_HEIGHT = 5.0


def _rotate_xy(dx: float, dy: float, heading_deg: float) -> tuple[float, float]:
    h = math.radians(heading_deg)
    return (dx * math.cos(h) - dy * math.sin(h), dx * math.sin(h) + dy * math.cos(h))


def _road_and_sidewalk_boxes() -> list[tuple[tuple[float, float, float], tuple[float, float, float, float], tuple[float, float, float]]]:
    boxes = []
    z_road = -ROAD_THICKNESS / 2.0
    # Main road, full length.
    main_len = MAIN_ROAD_Y[1] - MAIN_ROAD_Y[0]
    main_w = MAIN_ROAD_X[1] - MAIN_ROAD_X[0]
    boxes.append(((main_w, main_len, ROAD_THICKNESS), ROAD_COLOR, (0.0, (MAIN_ROAD_Y[0] + MAIN_ROAD_Y[1]) / 2.0, z_road)))
    # Cross road, split around the main road so the two boxes do not overlap.
    cross_d = CROSS_ROAD_Y[1] - CROSS_ROAD_Y[0]
    cross_cy = (CROSS_ROAD_Y[0] + CROSS_ROAD_Y[1]) / 2.0
    for x0, x1 in ((CROSS_ROAD_X[0], MAIN_ROAD_X[0]), (MAIN_ROAD_X[1], CROSS_ROAD_X[1])):
        boxes.append(((x1 - x0, cross_d, ROAD_THICKNESS), ROAD_COLOR, ((x0 + x1) / 2.0, cross_cy, z_road)))
    # Sidewalks.
    for cx, cy, sx, sy in SIDEWALKS:
        boxes.append(((sx, sy, SIDEWALK_HEIGHT), SIDEWALK_COLOR, (cx, cy, SIDEWALK_HEIGHT / 2.0)))
    return boxes


def _marking_boxes() -> list[tuple[tuple[float, float, float], tuple[float, float, float, float], tuple[float, float, float]]]:
    boxes = []
    z = ROAD_THICKNESS / 2.0 + 0.005
    dash_len, gap, width = 2.8, 2.2, 0.18
    step = dash_len + gap

    def add_dashes(fixed: float, start: float, end: float, along_y: bool) -> None:
        pos = start
        while pos + dash_len <= end:
            mid = pos + dash_len / 2.0
            if along_y:
                boxes.append(((width, dash_len, 0.01), LINE_COLOR, (fixed, mid, z)))
            else:
                boxes.append(((dash_len, width, 0.01), LINE_COLOR, (mid, fixed, z)))
            pos += step

    centre_x = (MAIN_ROAD_X[0] + MAIN_ROAD_X[1]) / 2.0
    add_dashes(centre_x, MAIN_ROAD_Y[0] + 2.0, CROSS_ROAD_Y[0] - 1.0, True)
    add_dashes(centre_x, CROSS_ROAD_Y[1] + 1.0, MAIN_ROAD_Y[1] - 2.0, True)
    centre_y = (CROSS_ROAD_Y[0] + CROSS_ROAD_Y[1]) / 2.0
    add_dashes(centre_y, CROSS_ROAD_X[0] + 2.0, MAIN_ROAD_X[0] - 1.0, False)
    add_dashes(centre_y, MAIN_ROAD_X[1] + 1.0, CROSS_ROAD_X[1] - 2.0, False)
    return boxes


def _building_boxes() -> list[tuple[tuple[float, float, float], tuple[float, float, float, float], tuple[float, float, float]]]:
    boxes = []
    for b in BUILDINGS:
        cx, cy = b.center
        w, d, h = b.size
        wall = b.wall
        roof = (wall[0] * 0.72, wall[1] * 0.72, wall[2] * 0.72, 1.0)
        boxes.append(((w, d, h), wall, (cx, cy, h / 2.0)))
        # Roof cap, slightly wider than the walls.
        boxes.append(((w + 0.5, d + 0.5, 0.6), roof, (cx, cy, h + 0.3)))

        # Window bands on each requested facade.
        for facade in b.facades:
            if facade in ("east", "west"):
                length = d - 3.0
                x = cx + (w / 2.0 + 0.04 if facade == "east" else -w / 2.0 - 0.04)
                z = 3.5
                while z + 1.2 < h - 1.0:
                    boxes.append(((0.08, length, 1.2), WINDOW_COLOR, (x, cy, z)))
                    z += 3.6
            else:
                length = w - 3.0
                y = cy + (d / 2.0 + 0.04 if facade == "north" else -d / 2.0 - 0.04)
                z = 3.5
                while z + 1.2 < h - 1.0:
                    boxes.append(((length, 0.08, 1.2), WINDOW_COLOR, (cx, y, z)))
                    z += 3.6
    return boxes


def _lamp_boxes() -> list[tuple[tuple[float, float, float], tuple[float, float, float, float], tuple[float, float, float]]]:
    # Local lamp shape: base, pole, arm toward +Y, head at the arm end.
    local = [
        ((0.40, 0.40, 0.30), LAMP_POLE_COLOR, (0.0, 0.0, 0.15)),
        ((0.12, 0.12, POLE_HEIGHT), LAMP_POLE_COLOR, (0.0, 0.0, POLE_HEIGHT / 2.0)),
        ((0.10, 1.10, 0.10), LAMP_POLE_COLOR, (0.0, 0.50, POLE_HEIGHT - 0.05)),
        ((0.34, 0.55, 0.14), LAMP_HEAD_COLOR, (0.0, 0.95, POLE_HEIGHT - 0.14)),
    ]
    boxes = []
    for x, y, heading in LAMP_POSTS:
        for size, color, (lx, ly, lz) in local:
            dx, dy = _rotate_xy(lx, ly, heading)
            boxes.append((size, color, (x + dx, y + dy, lz)))
    return boxes


class CityBlock:
    """Visuals plus static Bullet colliders for one city block."""

    def __init__(self, parent: NodePath, world: BulletWorld) -> None:
        self.node = parent.attachNewNode("city_block")
        self.colliders: list[NodePath] = []

        surfaces = make_boxes("block_surfaces", _road_and_sidewalk_boxes())
        surfaces.reparentTo(self.node)
        markings = make_boxes("block_markings", _marking_boxes())
        markings.reparentTo(self.node)
        buildings = make_boxes("block_buildings", _building_boxes())
        buildings.reparentTo(self.node)
        lamps = make_boxes("block_lamps", _lamp_boxes())
        lamps.reparentTo(self.node)

        # Colliders: sidewalks, buildings (walls + roof cap), and lamp poles.
        for cx, cy, sx, sy in SIDEWALKS:
            self._add_static_box(world, "sidewalk", (cx, cy, SIDEWALK_HEIGHT / 2.0), (sx, sy, SIDEWALK_HEIGHT))
        for b in BUILDINGS:
            cx, cy = b.center
            w, d, h = b.size
            total_h = h + 0.6
            self._add_static_box(world, b.name, (cx, cy, total_h / 2.0), (w, d, total_h))
        for x, y, _heading in LAMP_POSTS:
            self._add_static_box(world, "lamp_pole", (x, y, POLE_HEIGHT / 2.0), (0.24, 0.24, POLE_HEIGHT))

    @property
    def collider_count(self) -> int:
        return len(self.colliders)

    def _add_static_box(self, world: BulletWorld, name: str, center, size) -> None:
        node = BulletRigidBodyNode(name)
        node.addShape(BulletBoxShape(Vec3(size[0] / 2.0, size[1] / 2.0, size[2] / 2.0)))
        np = self.node.attachNewNode(node)
        np.setPos(*center)
        # Static bodies only collide; they do not need a visible mesh.
        node.setFriction(0.8)
        world.attachRigidBody(node)
        self.colliders.append(np)
