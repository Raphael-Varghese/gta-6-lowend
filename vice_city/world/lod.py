"""Distant LOD tile geometry (Distant Horizons style): cheap far versions of each chunk.

Every 100 m chunk has a second, much lighter mesh used outside the near grid:
two full road strips, a flat block pad, and one plain box per building or plaza.
It has no sidewalks, road markings, lamps, roof caps, windows, or colliders, so
a tile costs about 100 to 130 triangles (about 1/20 of the detailed near mesh).
The same seeded building layout is used, so the far skyline matches the city
the player reaches later.

`lod_boxes` is pure Python and safe for the streaming worker thread.
"""

from __future__ import annotations

from .chunk import (
    BLOCK_MARGIN,
    CHUNK_SIZE,
    ROAD_COLOR,
    ROAD_HALF_WIDTH,
    Box,
)
from .city_generator import CITY_SEED, PALETTE, generate_buildings

# Flat paved tone for the block interior (a muted mix of sidewalk and shade).
LOD_PAD_COLOR = (0.36, 0.36, 0.41, 1.0)
LOD_PLAZA_COLOR = (0.42, 0.58, 0.40, 1.0)
LOD_ROAD_THICKNESS = 0.04
LOD_ROAD_Z = 0.02  # centre height: road top sits 2 cm above the global ground plane
LOD_PAD_SIZE = CHUNK_SIZE - 2.0 * BLOCK_MARGIN  # 81 m
LOD_PAD_THICKNESS = 0.06
LOD_PAD_Z = 0.02
LOD_BASE_BOXES = 3  # two road strips + one block pad


def lod_boxes(i: int, j: int, seed: int = CITY_SEED) -> list[Box]:
    """Return the flat box list for the distant LOD tile of chunk (i, j)."""
    ox, oy = i * CHUNK_SIZE, j * CHUNK_SIZE
    half = CHUNK_SIZE / 2.0
    width = 2.0 * ROAD_HALF_WIDTH
    boxes: list[Box] = [
        # Vertical road on the west edge (full 100 m) and horizontal road on
        # the south edge (full 100 m); they overlap only at their own colour.
        ((width, CHUNK_SIZE, LOD_ROAD_THICKNESS), ROAD_COLOR, (ox, oy + half, LOD_ROAD_Z)),
        ((CHUNK_SIZE, width, LOD_ROAD_THICKNESS), ROAD_COLOR, (ox + half, oy, LOD_ROAD_Z)),
        # Paved pad under the block interior, so blocks read as blocks from afar.
        (
            (LOD_PAD_SIZE, LOD_PAD_SIZE, LOD_PAD_THICKNESS),
            LOD_PAD_COLOR,
            (ox + half, oy + half, LOD_PAD_Z),
        ),
    ]
    lots = generate_buildings(
        i,
        j,
        seed=seed,
        block_min=BLOCK_MARGIN,
        block_max=CHUNK_SIZE - BLOCK_MARGIN,
        chunk_size=CHUNK_SIZE,
    )
    for lot in lots:
        cx, cy = ox + lot.cx, oy + lot.cy
        if lot.is_plaza:
            boxes.append(((lot.width, lot.depth, lot.height), LOD_PLAZA_COLOR, (cx, cy, lot.height / 2.0)))
        else:
            wall = PALETTE[lot.color_index]
            boxes.append(((lot.width, lot.depth, lot.height), wall, (cx, cy, lot.height / 2.0)))
    return boxes


def lod_triangles_per_box() -> int:
    """Triangles in one box of a LOD tile mesh (12: two per face)."""
    return 12
