"""Road graph for traffic: intersection nodes, lane offsets, and junction transitions.

The city roads are straight lines on a 100 m grid:

- vertical roads at x = i * ROAD_SPACING,
- horizontal roads at y = j * ROAD_SPACING.

An intersection node `(i, j)` is the crossing at `(i * 100, j * 100)`. Traffic
drives on the right side of the road, one lane per direction at
`LANE_OFFSET` metres from the road centre line. A straight lane leg runs from
just outside one intersection to just outside the next one, `STRAIGHT_LENGTH`
= 88 m. Across a junction a car drives either straight (12 m) or follows a
quadratic curve to the right or left lane.

All functions here are pure Python and do not touch Panda3D or Bullet.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

ROAD_SPACING = 100.0
ROAD_HALF_WIDTH = 6.0
LANE_OFFSET = 3.0
STRAIGHT_LENGTH = ROAD_SPACING - 2.0 * ROAD_HALF_WIDTH  # 88 m between junctions
TRANSITION_STRAIGHT = 2.0 * ROAD_HALF_WIDTH  # 12 m across a junction

NORTH = (0, 1)
EAST = (1, 0)
SOUTH = (0, -1)
WEST = (-1, 0)
DIRECTIONS = (NORTH, EAST, SOUTH, WEST)

# At a junction a car goes straight most of the time, and turns otherwise.
STRAIGHT_CHANCE = 0.55
RIGHT_CHANCE = 0.25
# Left turns get the remaining 0.20.

CURVE_SAMPLES = 16  # line segments used to follow a junction curve

Node = tuple[int, int]
Direction = tuple[int, int]
Point = tuple[float, float]


def right_of(direction: Direction) -> Direction:
    """Return the direction 90 degrees to the right (clockwise)."""
    dx, dy = direction
    return (dy, -dx)


def left_of(direction: Direction) -> Direction:
    """Return the direction 90 degrees to the left (counter-clockwise)."""
    dx, dy = direction
    return (-dy, dx)


def direction_heading(direction: Direction) -> float:
    """Return the Panda3D heading in degrees for a travel direction (+Y is 0)."""
    dx, dy = direction
    return math.degrees(math.atan2(-dx, dy))


def choose_next_direction(rng, direction: Direction) -> Direction:
    """Pick straight, right, or left at the next junction (never a U-turn)."""
    roll = rng.random()
    if roll < STRAIGHT_CHANCE:
        return direction
    if roll < STRAIGHT_CHANCE + RIGHT_CHANCE:
        return right_of(direction)
    return left_of(direction)


def lane_start(node: Node, direction: Direction) -> Point:
    """Start of a straight lane leg: just after the intersection at `node`."""
    dx, dy = direction
    rx, ry = right_of(direction)
    return (
        node[0] * ROAD_SPACING + dx * ROAD_HALF_WIDTH + rx * LANE_OFFSET,
        node[1] * ROAD_SPACING + dy * ROAD_HALF_WIDTH + ry * LANE_OFFSET,
    )


def lane_end(node: Node, direction: Direction) -> Point:
    """End of a straight lane leg: just before the intersection at `node`."""
    dx, dy = direction
    rx, ry = right_of(direction)
    return (
        node[0] * ROAD_SPACING - dx * ROAD_HALF_WIDTH + rx * LANE_OFFSET,
        node[1] * ROAD_SPACING - dy * ROAD_HALF_WIDTH + ry * LANE_OFFSET,
    )


def lane_point(node: Node, direction: Direction, s: float) -> Point:
    """Point on the straight lane leg from `node` at distance `s` (0..88)."""
    sx, sy = lane_start(node, direction)
    dx, dy = direction
    return (sx + dx * s, sy + dy * s)


def owner_chunk(direction: Direction, x: float, y: float) -> tuple[int, int]:
    """Return the chunk that owns the road under a car at (x, y) heading `direction`.

    A chunk owns the vertical road on its west edge and the horizontal road on
    its south edge. A car on the right-hand lane sitting on the other side of
    the road centre line still belongs to the chunk that owns that road.
    """
    if direction[0] == 0:
        return (round(x / ROAD_SPACING), math.floor(y / ROAD_SPACING))
    return (math.floor(x / ROAD_SPACING), round(y / ROAD_SPACING))


def is_on_road(x: float, y: float, tolerance: float = ROAD_HALF_WIDTH + 1e-6) -> bool:
    """Return True if (x, y) is on a road surface: a road lane or an intersection."""
    dx = x - round(x / ROAD_SPACING) * ROAD_SPACING
    dy = y - round(y / ROAD_SPACING) * ROAD_SPACING
    return abs(dx) <= tolerance or abs(dy) <= tolerance


@dataclass(frozen=True)
class PathCurve:
    """A short polyline across one junction, followed by arc length."""

    points: tuple[Point, ...]
    cumulative: tuple[float, ...]
    length: float
    start_heading: float
    end_heading: float

    def sample(self, s: float) -> tuple[float, float, float]:
        """Return (x, y, heading_deg) at distance `s` along the curve."""
        if s <= 0.0:
            return (self.points[0][0], self.points[0][1], self.start_heading)
        if s >= self.length:
            return (self.points[-1][0], self.points[-1][1], self.end_heading)
        lo, hi = 0, len(self.cumulative) - 1
        while lo + 1 < hi:
            mid = (lo + hi) // 2
            if self.cumulative[mid] <= s:
                lo = mid
            else:
                hi = mid
        x0, y0 = self.points[lo]
        x1, y1 = self.points[hi]
        span = self.cumulative[hi] - self.cumulative[lo]
        t = 0.0 if span <= 0.0 else (s - self.cumulative[lo]) / span
        heading = math.degrees(math.atan2(-(x1 - x0), y1 - y0))
        return (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, heading)


def _make_curve(points: tuple[Point, ...], start_heading: float, end_heading: float) -> PathCurve:
    cumulative = [0.0]
    for index in range(1, len(points)):
        x0, y0 = points[index - 1]
        x1, y1 = points[index]
        cumulative.append(cumulative[-1] + math.hypot(x1 - x0, y1 - y0))
    return PathCurve(
        points=points,
        cumulative=tuple(cumulative),
        length=cumulative[-1],
        start_heading=start_heading,
        end_heading=end_heading,
    )


def make_transition(node: Node, incoming: Direction, outgoing: Direction) -> PathCurve:
    """Build the path across the junction at `node` from `incoming` to `outgoing`.

    `incoming` and `outgoing` must be the same direction (straight through) or
    perpendicular (a right or left turn). A U-turn raises ValueError.
    """
    start = lane_end(node, incoming)
    end = lane_start(node, outgoing)
    start_heading = direction_heading(incoming)
    end_heading = direction_heading(outgoing)

    if outgoing == incoming:
        return _make_curve((start, end), start_heading, end_heading)

    if outgoing == (-incoming[0], -incoming[1]):
        raise ValueError("Traffic cannot make a U-turn")

    bx = node[0] * ROAD_SPACING
    by = node[1] * ROAD_SPACING
    rx_in, ry_in = right_of(incoming)
    rx_out, ry_out = right_of(outgoing)
    if incoming[0] == 0:  # incoming lane is vertical, outgoing lane is horizontal
        control = (bx + rx_in * LANE_OFFSET, by + ry_out * LANE_OFFSET)
    else:  # incoming lane is horizontal, outgoing lane is vertical
        control = (bx + rx_out * LANE_OFFSET, by + ry_in * LANE_OFFSET)

    points = []
    for step in range(CURVE_SAMPLES + 1):
        t = step / CURVE_SAMPLES
        u = 1.0 - t
        x = u * u * start[0] + 2.0 * u * t * control[0] + t * t * end[0]
        y = u * u * start[1] + 2.0 * u * t * control[1] + t * t * end[1]
        points.append((x, y))
    return _make_curve(tuple(points), start_heading, end_heading)
