"""One streamed city chunk: a 100 m grid cell with roads, sidewalks, buildings, lamps.

Chunk (i, j) covers x in [i*S, (i+1)*S] and y in [j*S, (j+1)*S]. It owns the
vertical road centred on its west edge (x = i*S) and the horizontal road
centred on its south edge (y = j*S). The intersection at the south-west corner
(i*S, j*S) is also owned by this chunk, so road segments tile without overlaps
or gaps.

`build_chunk_data` is pure Python and does not touch the scene graph or Bullet,
so a worker thread can call it in the background.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

CHUNK_SIZE = 100.0
ROAD_HALF_WIDTH = 6.0
ROAD_THICKNESS = 0.05
SIDEWALK_WIDTH = 3.5
SIDEWALK_HEIGHT = 0.15

# -- colours ---------------------------------------------------------------

ROAD_COLOR = (0.15, 0.16, 0.18, 1.0)
LINE_COLOR = (0.92, 0.88, 0.55, 1.0)
SIDEWALK_COLOR = (0.55, 0.55, 0.58, 1.0)
WINDOW_COLOR = (0.18, 0.28, 0.40, 1.0)
LAMP_POLE_COLOR = (0.22, 0.24, 0.28, 1.0)
LAMP_HEAD_COLOR = (1.0, 0.90, 0.58, 1.0)

PALETTE = (
    (0.93, 0.55, 0.60, 1.0),  # pink
    (0.98, 0.78, 0.45, 1.0),  # amber
    (0.45, 0.75, 0.72, 1.0),  # teal
    (0.62, 0.55, 0.80, 1.0),  # lavender
    (0.95, 0.68, 0.52, 1.0),  # coral
    (0.80, 0.86, 0.72, 1.0),  # mint
    (0.90, 0.86, 0.80, 1.0),  # cream
    (0.85, 0.45, 0.55, 1.0),  # rose
)

# -- building template (offsets from the chunk origin) ---------------------

BUILDING_WIDTH = 32.0
BUILDING_DEPTH = 30.0
BUILDING_COLUMNS = (("west", 29.5), ("east", 70.5))
BUILDING_ROWS = (("south", 29.5), ("north", 70.5))
BASE_HEIGHTS = (20.0, 28.0, 16.0, 24.0)
ROOF_EXTRA = 0.6

# -- lamp template ---------------------------------------------------------

POLE_HEIGHT = 5.0
LAMP_SIDES = (
    # (x offset, y offset, heading) per side; arm points toward the road.
    (6.4, None, 90.0),  # west sidewalk, arm to -X
    (93.6, None, -90.0),  # east sidewalk, arm to +X
    (None, 6.4, 180.0),  # south sidewalk, arm to -Y
    (None, 93.6, 0.0),  # north sidewalk, arm to +Y
)
LAMP_ALONG = (20.0, 50.0, 80.0)
LAMP_PARTS = (
    ((0.40, 0.40, 0.30), LAMP_POLE_COLOR, (0.0, 0.0, 0.15)),
    ((0.12, 0.12, POLE_HEIGHT), LAMP_POLE_COLOR, (0.0, 0.0, POLE_HEIGHT / 2.0)),
    ((0.10, 1.10, 0.10), LAMP_POLE_COLOR, (0.0, 0.50, POLE_HEIGHT - 0.05)),
    ((0.34, 0.55, 0.14), LAMP_HEAD_COLOR, (0.0, 0.95, POLE_HEIGHT - 0.14)),
)

Box = tuple[tuple[float, float, float], tuple[float, float, float, float], tuple[float, float, float]]
Collider = tuple[str, tuple[float, float, float], tuple[float, float, float]]


@dataclass(frozen=True)
class ChunkData:
    """Plain geometry data for one chunk: near LOD boxes, far LOD boxes, colliders."""

    coord: tuple[int, int]
    near_boxes: list[Box]
    far_boxes: list[Box]
    colliders: list[Collider]


def chunk_center(coord: tuple[int, int]) -> tuple[float, float]:
    """Return the centre point of a chunk."""
    return ((coord[0] + 0.5) * CHUNK_SIZE, (coord[1] + 0.5) * CHUNK_SIZE)


def chunk_for_point(x: float, y: float) -> tuple[int, int]:
    """Return the chunk coordinate that contains point (x, y)."""
    return (math.floor(x / CHUNK_SIZE), math.floor(y / CHUNK_SIZE))


def _rotate_xy(dx: float, dy: float, heading_deg: float) -> tuple[float, float]:
    h = math.radians(heading_deg)
    return (dx * math.cos(h) - dy * math.sin(h), dx * math.sin(h) + dy * math.cos(h))


def _road_boxes(ox: float, oy: float) -> list[Box]:
    z = -ROAD_THICKNESS / 2.0
    half = ROAD_HALF_WIDTH
    inner = CHUNK_SIZE - 2.0 * half  # 88 m between intersections
    mid = CHUNK_SIZE / 2.0
    return [
        # Intersection at the south-west corner.
        ((2.0 * half, 2.0 * half, ROAD_THICKNESS), ROAD_COLOR, (ox, oy, z)),
        # Vertical road (west edge), between the corner intersections.
        ((2.0 * half, inner, ROAD_THICKNESS), ROAD_COLOR, (ox, oy + mid, z)),
        # Horizontal road (south edge), between the corner intersections.
        ((inner, 2.0 * half, ROAD_THICKNESS), ROAD_COLOR, (ox + mid, oy, z)),
    ]


def _sidewalk_boxes(ox: float, oy: float) -> list[Box]:
    w = SIDEWALK_WIDTH
    h = SIDEWALK_HEIGHT
    z = h / 2.0
    inner = CHUNK_SIZE - 2.0 * ROAD_HALF_WIDTH  # 88 m
    mid_inner = CHUNK_SIZE - 2.0 * ROAD_HALF_WIDTH - 2.0 * w  # 81 m between corners
    mid = CHUNK_SIZE / 2.0
    boxes = [
        # West and east strips run the full inner length; south and north strips
        # fill the space between them.
        ((w, inner, h), SIDEWALK_COLOR, (ox + ROAD_HALF_WIDTH + w / 2.0, oy + mid, z)),
        ((w, inner, h), SIDEWALK_COLOR, (ox + CHUNK_SIZE - ROAD_HALF_WIDTH - w / 2.0, oy + mid, z)),
        ((mid_inner, w, h), SIDEWALK_COLOR, (ox + mid, oy + ROAD_HALF_WIDTH + w / 2.0, z)),
        ((mid_inner, w, h), SIDEWALK_COLOR, (ox + mid, oy + CHUNK_SIZE - ROAD_HALF_WIDTH - w / 2.0, z)),
    ]
    return boxes


def _marking_boxes(ox: float, oy: float) -> list[Box]:
    boxes = []
    z = ROAD_THICKNESS / 2.0 + 0.005
    dash_len, gap, width = 2.8, 2.2, 0.18
    step = dash_len + gap
    start = 8.0
    end = CHUNK_SIZE - 8.0
    pos = start
    while pos + dash_len <= end:
        mid = pos + dash_len / 2.0
        # Dashes along the vertical road (x = ox).
        boxes.append(((width, dash_len, 0.01), LINE_COLOR, (ox, oy + mid, z)))
        # Dashes along the horizontal road (y = oy).
        boxes.append(((dash_len, width, 0.01), LINE_COLOR, (ox + mid, oy, z)))
        pos += step
    return boxes


def _window_band(facade: str, cx: float, cy: float, w: float, d: float, z: float) -> Box:
    if facade == "east":
        return ((0.08, d - 3.0, 1.2), WINDOW_COLOR, (cx + w / 2.0 + 0.04, cy, z))
    if facade == "west":
        return ((0.08, d - 3.0, 1.2), WINDOW_COLOR, (cx - w / 2.0 - 0.04, cy, z))
    if facade == "north":
        return ((w - 3.0, 0.08, 1.2), WINDOW_COLOR, (cx, cy + d / 2.0 + 0.04, z))
    return ((w - 3.0, 0.08, 1.2), WINDOW_COLOR, (cx, cy - d / 2.0 - 0.04, z))


def _building_layout(i: int, j: int):
    """Return the four building boxes for this chunk with seeded height/color shifts."""
    shift = (i * 3 + j * 5) % 4
    items = []
    index = 0
    for row_name, row_y in BUILDING_ROWS:
        for column_name, column_x in BUILDING_COLUMNS:
            height = BASE_HEIGHTS[(index + shift) % len(BASE_HEIGHTS)]
            color = PALETTE[(index + shift * 2) % len(PALETTE)]
            facades = (column_name, row_name)
            items.append((column_x, row_y, height, color, facades))
            index += 1
    return items


def _building_boxes(ox: float, oy: float, i: int, j: int) -> tuple[list[Box], list[Box], list[Collider]]:
    near: list[Box] = []
    far: list[Box] = []
    colliders: list[Collider] = []
    w, d = BUILDING_WIDTH, BUILDING_DEPTH
    for column_x, row_y, h, wall, facades in _building_layout(i, j):
        cx, cy = ox + column_x, oy + row_y
        roof = (wall[0] * 0.72, wall[1] * 0.72, wall[2] * 0.72, 1.0)
        wall_box = ((w, d, h), wall, (cx, cy, h / 2.0))
        far.append(wall_box)
        near.append(wall_box)
        near.append(((w + 0.5, d + 0.5, ROOF_EXTRA), roof, (cx, cy, h + ROOF_EXTRA / 2.0)))
        for facade in facades:
            z = 3.5
            while z + 1.2 < h - 1.0:
                near.append(_window_band(facade, cx, cy, w, d, z))
                z += 3.6
        total_h = h + ROOF_EXTRA
        colliders.append(("building", (cx, cy, total_h / 2.0), (w, d, total_h)))
    return near, far, colliders


def _lamp_boxes_and_colliders(ox: float, oy: float) -> tuple[list[Box], list[Collider]]:
    boxes: list[Box] = []
    colliders: list[Collider] = []
    for x_off, y_off, heading in LAMP_SIDES:
        for along in LAMP_ALONG:
            if x_off is not None:
                lx, ly = ox + x_off, oy + along
            else:
                lx, ly = ox + along, oy + y_off
            for size, color, (px, py, pz) in LAMP_PARTS:
                dx, dy = _rotate_xy(px, py, heading)
                boxes.append((size, color, (lx + dx, ly + dy, pz)))
            colliders.append(("lamp_pole", (lx, ly, POLE_HEIGHT / 2.0), (0.24, 0.24, POLE_HEIGHT)))
    return boxes, colliders


def build_chunk_data(i: int, j: int) -> ChunkData:
    """Build all geometry and collider data for chunk (i, j). Safe for a worker thread."""
    ox, oy = i * CHUNK_SIZE, j * CHUNK_SIZE
    roads = _road_boxes(ox, oy)
    sidewalks = _sidewalk_boxes(ox, oy)
    base = roads + sidewalks

    near: list[Box] = list(base)
    far: list[Box] = list(base)

    near.extend(_marking_boxes(ox, oy))

    building_near, building_far, building_colliders = _building_boxes(ox, oy, i, j)
    near.extend(building_near)
    far.extend(building_far)

    lamp_boxes, lamp_colliders = _lamp_boxes_and_colliders(ox, oy)
    near.extend(lamp_boxes)

    colliders: list[Collider] = []
    w = SIDEWALK_WIDTH
    h = SIDEWALK_HEIGHT
    inner = CHUNK_SIZE - 2.0 * ROAD_HALF_WIDTH
    mid_inner = inner - 2.0 * w
    mid = CHUNK_SIZE / 2.0
    colliders.extend(
        [
            ("sidewalk", (ox + ROAD_HALF_WIDTH + w / 2.0, oy + mid, h / 2.0), (w, inner, h)),
            ("sidewalk", (ox + CHUNK_SIZE - ROAD_HALF_WIDTH - w / 2.0, oy + mid, h / 2.0), (w, inner, h)),
            ("sidewalk", (ox + mid, oy + ROAD_HALF_WIDTH + w / 2.0, h / 2.0), (mid_inner, w, h)),
            ("sidewalk", (ox + mid, oy + CHUNK_SIZE - ROAD_HALF_WIDTH - w / 2.0, h / 2.0), (mid_inner, w, h)),
        ]
    )
    colliders.extend(building_colliders)
    colliders.extend(lamp_colliders)

    return ChunkData(coord=(i, j), near_boxes=near, far_boxes=far, colliders=colliders)
