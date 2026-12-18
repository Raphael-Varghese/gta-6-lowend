"""Stage 6 (M5): seeded procedural city layout.

Each 100 m chunk holds one city block. The block interior sits inside the
sidewalks: offsets `[block_min, block_max]` on both axes. The interior is split
into a 2 x 2 grid of lots. For each lot the generator uses a random number
stream seeded from the world seed and the chunk coordinate, so:

- the same chunk always gets the same buildings on every run,
- the same chunk gets a different layout when the world seed changes,
- neighbouring chunks look different from each other.

Building heights fall with distance from the city centre, so tall towers cluster
near the origin and lower buildings stand farther out. Some lots hold two
narrower buildings. Some lots are left open as a low plaza.

`generate_buildings` is pure Python and does not touch the scene graph or
Bullet, so the streaming worker thread can call it in the background.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

CITY_SEED = 20260718
CHUNK_SIZE = 100.0

BLOCK_GAP = 1.5  # minimum gap between a building and the sidewalk or lot edge
SPLIT_CHANCE = 0.35  # chance that a lot holds two buildings
PLAZA_CHANCE = 0.07  # chance that a lot is an open low plaza
PLAZA_HEIGHT = 1.2
MIN_SIDE = 7.0
MAX_HEIGHT = 90.0
DOWNTOWN_RADIUS = 1200.0  # metres; tower height fades to zero at this distance
TOWER_CHANCE = 0.15
TOWER_CHANCE_DOWNTOWN = 0.25
TOWER_STRETCH = (1.2, 1.6)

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


@dataclass(frozen=True)
class BuildingLot:
    """One building or plaza in a chunk. `cx` and `cy` are offsets from the chunk origin."""

    cx: float
    cy: float
    width: float
    depth: float
    height: float
    color_index: int
    facades: tuple[str, ...]
    is_plaza: bool = False


def _single_rect(rng: random.Random, x0: float, y0: float, x1: float, y1: float):
    """Pick one random rectangular footprint inside `[x0, x1] x [y0, y1]` with a gap to the edges."""
    max_w = max(MIN_SIDE, (x1 - x0) - 2.0 * BLOCK_GAP)
    max_d = max(MIN_SIDE, (y1 - y0) - 2.0 * BLOCK_GAP)
    w = rng.uniform(min(max_w, 16.0), max_w)
    d = rng.uniform(min(max_d, 14.0), max_d)
    cx = rng.uniform(x0 + BLOCK_GAP + w / 2.0, x1 - BLOCK_GAP - w / 2.0)
    cy = rng.uniform(y0 + BLOCK_GAP + d / 2.0, y1 - BLOCK_GAP - d / 2.0)
    return (cx, cy, w, d)


def _cell_rects(rng: random.Random, x0: float, y0: float, x1: float, y1: float):
    """Return one footprint for the lot, or two side-by-side footprints along the long axis."""
    if rng.random() < SPLIT_CHANCE:
        if (x1 - x0) >= (y1 - y0):
            mid = (x0 + x1) / 2.0
            return [_single_rect(rng, x0, y0, mid, y1), _single_rect(rng, mid, y0, x1, y1)]
        mid = (y0 + y1) / 2.0
        return [_single_rect(rng, x0, y0, x1, mid), _single_rect(rng, x0, mid, x1, y1)]
    return [_single_rect(rng, x0, y0, x1, y1)]


def generate_buildings(
    i: int,
    j: int,
    *,
    seed: int = CITY_SEED,
    block_min: float = 9.5,
    block_max: float = 90.5,
    chunk_size: float = CHUNK_SIZE,
) -> list[BuildingLot]:
    """Return the seeded building and plaza layout for chunk (i, j)."""
    rng = random.Random(f"{seed}:{i}:{j}")
    wx = (i + 0.5) * chunk_size
    wy = (j + 0.5) * chunk_size
    downtown = max(0.0, 1.0 - math.hypot(wx, wy) / DOWNTOWN_RADIUS)
    mid = (block_min + block_max) / 2.0
    cell = (block_max - block_min) / 2.0

    lots: list[BuildingLot] = []
    for row in range(2):
        for col in range(2):
            x0 = block_min + col * cell
            y0 = block_min + row * cell
            for cx, cy, w, d in _cell_rects(rng, x0, y0, x0 + cell, y0 + cell):
                color_index = rng.randrange(len(PALETTE))
                if rng.random() < PLAZA_CHANCE:
                    lots.append(
                        BuildingLot(cx, cy, w, d, PLAZA_HEIGHT, color_index, (), is_plaza=True)
                    )
                    continue
                low = 10.0 + 6.0 * downtown
                high = 24.0 + 44.0 * downtown
                height = rng.uniform(low, high)
                if rng.random() < TOWER_CHANCE + TOWER_CHANCE_DOWNTOWN * downtown:
                    height *= rng.uniform(*TOWER_STRETCH)
                height = min(round(height, 1), MAX_HEIGHT)
                fx = "west" if cx < mid else "east"
                fy = "south" if cy < mid else "north"
                lots.append(BuildingLot(cx, cy, w, d, height, color_index, (fx, fy)))
    return lots
