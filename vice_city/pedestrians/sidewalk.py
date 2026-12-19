"""Sidewalk loop geometry for pedestrians around one city block.

Each chunk block has a sidewalk strip around its interior. The strip lies
between `ROAD_HALF_WIDTH` (6 m) and `BLOCK_MARGIN` (9.5 m) from the block
edges. Pedestrians walk on the centre line of that strip: a rectangle with
corners at `PATH_INSET` (7.75 m) and `CHUNK_SIZE - PATH_INSET` (92.25 m) from
the block origin. One side is 84.5 m and the loop is 338 m long.

The loop runs from the south-west corner north, then east, then south, then
west. All functions here are pure Python and do not touch Panda3D or Bullet.
"""

from __future__ import annotations

import math

CHUNK_SIZE = 100.0
ROAD_HALF_WIDTH = 6.0
SIDEWALK_WIDTH = 3.5
BLOCK_MARGIN = ROAD_HALF_WIDTH + SIDEWALK_WIDTH  # 9.5 m from the block edge
SIDEWALK_HEIGHT = 0.15
PATH_INSET = ROAD_HALF_WIDTH + SIDEWALK_WIDTH / 2.0  # 7.75 m
SIDE_LENGTH = CHUNK_SIZE - 2.0 * PATH_INSET  # 84.5 m
LOOP_LENGTH = 4.0 * SIDE_LENGTH  # 338 m
CORNER_SMOOTH = 0.5  # metres on each side used to blend the heading at a corner

Block = tuple[int, int]


def on_sidewalk(x: float, y: float, block: Block) -> bool:
    """Return True if (x, y) lies on the sidewalk strip around the block's interior."""
    lx = x - block[0] * CHUNK_SIZE
    ly = y - block[1] * CHUNK_SIZE
    outer_min = ROAD_HALF_WIDTH
    outer_max = CHUNK_SIZE - ROAD_HALF_WIDTH
    if not (
        outer_min - 1e-9 <= lx <= outer_max + 1e-9
        and outer_min - 1e-9 <= ly <= outer_max + 1e-9
    ):
        return False
    lot_min = BLOCK_MARGIN
    lot_max = CHUNK_SIZE - BLOCK_MARGIN
    inside_lot = (
        lot_min + 1e-9 < lx < lot_max - 1e-9 and lot_min + 1e-9 < ly < lot_max - 1e-9
    )
    return not inside_lot


def sidewalk_point(block: Block, s: float) -> tuple[float, float]:
    """Return the point at distance `s` around the block's sidewalk loop."""
    wrapped = s % LOOP_LENGTH
    side = min(3, int(wrapped // SIDE_LENGTH))
    t = wrapped - side * SIDE_LENGTH
    ox = block[0] * CHUNK_SIZE
    oy = block[1] * CHUNK_SIZE
    inset = PATH_INSET
    far = CHUNK_SIZE - PATH_INSET
    if side == 0:  # west side, walking north (+Y)
        return (ox + inset, oy + inset + t)
    if side == 1:  # north side, walking east (+X)
        return (ox + inset + t, oy + far)
    if side == 2:  # east side, walking south (-Y)
        return (ox + far, oy + far - t)
    # south side, walking west (-X)
    return (ox + far - t, oy + inset)


def sidewalk_heading(block: Block, s: float, direction: int = 1) -> float:
    """Return the Panda3D heading in degrees for walking along the loop.

    The heading comes from two probes on each side of `s`, so it blends
    through 45 degrees near a corner instead of snapping by 90 degrees.
    `direction` is +1 for the loop order or -1 for the opposite way.
    """
    sign = 1 if direction >= 0 else -1
    ax, ay = sidewalk_point(block, s + sign * CORNER_SMOOTH)
    bx, by = sidewalk_point(block, s - sign * CORNER_SMOOTH)
    return math.degrees(math.atan2(-(ax - bx), ay - by))


def sidewalk_pose(block: Block, s: float, direction: int = 1) -> tuple[float, float, float]:
    """Return (x, y, heading_deg) at distance `s` around the loop."""
    x, y = sidewalk_point(block, s)
    return (x, y, sidewalk_heading(block, s, direction))
