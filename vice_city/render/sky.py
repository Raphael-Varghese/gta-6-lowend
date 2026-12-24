"""Sunset sky dome: gradient bands, a two-layer sun disc, and cloud streaks.

One unlit, unfogged, unshaded mesh of ~340 triangles with per-corner vertex
colours. It needs no textures and looks the same in shader and classic mode.
The dome is drawn first (background bin, no depth), so the city sits in front.
"""

from __future__ import annotations

import math

from panda3d.core import NodePath

from .lighting import (
    FOG_COLOR,
    SKY_BELOW,
    SKY_HIGH,
    SKY_LOW,
    SKY_MID,
    SKY_ZENITH,
    SUN_DIRECTION,
)
from .shapes import make_gradient_triangles

DOME_RADIUS = 3000.0
HORIZON_DROP = 30.0  # the horizon ring sits a little below the camera
DOME_SEGMENTS = 24
SUN_DISTANCE_FACTOR = 0.86
SUN_ANGLE_DEG = 3.2  # angular radius of the sun disc
SUN_HALO_SCALE = 2.4
SUN_SEGMENTS = 18
SUN_CORE_COLOR = (1.0, 0.97, 0.84, 1.0)
SUN_EDGE_COLOR = (1.0, 0.80, 0.46, 1.0)
SUN_HALO_COLOR = (1.0, 0.56, 0.40, 1.0)

# (azimuth, elevation, width, height, color, tip offset) for stylised cloud streaks.
CLOUDS = (
    (28.0, 7.5, 430.0, 34.0, (0.99, 0.62, 0.68, 1.0), 60.0),
    (64.0, 11.0, 360.0, 28.0, (0.86, 0.54, 0.80, 1.0), -40.0),
    (104.0, 6.0, 500.0, 38.0, (1.0, 0.72, 0.60, 1.0), 80.0),
    (148.0, 12.5, 380.0, 30.0, (0.78, 0.50, 0.84, 1.0), -30.0),
    (188.0, 7.0, 460.0, 32.0, (0.99, 0.60, 0.72, 1.0), 50.0),
    (228.0, 10.5, 420.0, 30.0, (0.90, 0.58, 0.78, 1.0), -60.0),
    (268.0, 6.5, 480.0, 36.0, (1.0, 0.70, 0.58, 1.0), 70.0),
    (312.0, 11.5, 350.0, 26.0, (0.84, 0.55, 0.82, 1.0), -35.0),
    (342.0, 8.0, 390.0, 28.0, (0.99, 0.66, 0.66, 1.0), 45.0),
)

def _ring(elevation_deg: float, color, radius: float = DOME_RADIUS) -> list:
    """Points for one elevation ring of the dome, with a shared color."""
    elev = math.radians(elevation_deg)
    ring_radius = radius * max(0.0, math.cos(elev))
    z = radius * math.sin(elev) - HORIZON_DROP
    points = []
    for i in range(DOME_SEGMENTS):
        az = 2.0 * math.pi * i / DOME_SEGMENTS
        points.append(((ring_radius * math.cos(az), ring_radius * math.sin(az), z), color))
    return points


def _dome_triangles() -> list:
    """Gradient triangles from below the horizon up to the zenith."""
    bands = (
        (-8.0, SKY_BELOW),
        (0.0, FOG_COLOR),
        (9.0, SKY_LOW),
        (24.0, SKY_MID),
        (46.0, SKY_HIGH),
    )
    rings = [_ring(elev, color) for elev, color in bands]
    tris = []
    for k in range(len(rings) - 1):
        lower, upper = rings[k], rings[k + 1]
        for i in range(DOME_SEGMENTS):
            j = (i + 1) % DOME_SEGMENTS
            tris.append((lower[i], upper[i], upper[j]))
            tris.append((lower[i], upper[j], lower[j]))
    # Cap: a triangle fan from the highest ring to the zenith.
    top = rings[-1]
    apex = ((0.0, 0.0, DOME_RADIUS - HORIZON_DROP), SKY_ZENITH)
    for i in range(DOME_SEGMENTS):
        j = (i + 1) % DOME_SEGMENTS
        tris.append((top[i], apex, top[j]))
    return tris


def _basis(direction):
    """Return two unit vectors that span the plane perpendicular to `direction`."""
    dx, dy, dz = direction
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    dx, dy, dz = dx / length, dy / length, dz / length
    # Right vector = up x direction (falls back to +X near the poles).
    ux, uy, uz = 0.0 * dz - 1.0 * dy, 1.0 * dx - 0.0 * dz, 0.0 * dy - 0.0 * dx
    ulen = math.sqrt(ux * ux + uy * uy + uz * uz)
    if ulen < 1e-6:
        ux, uy, uz = 1.0, 0.0, 0.0
    else:
        ux, uy, uz = ux / ulen, uy / ulen, uz / ulen
    # Up vector = direction x right.
    vx = dy * uz - dz * uy
    vy = dz * ux - dx * uz
    vz = dx * uy - dy * ux
    return (dx, dy, dz), (ux, uy, uz), (vx, vy, vz)


def _sun_triangles() -> list:
    """Two layered sun discs (halo + core) placed in the sun direction."""
    direction = (SUN_DIRECTION.x, SUN_DIRECTION.y, SUN_DIRECTION.z)
    d, u, v = _basis(direction)
    distance = DOME_RADIUS * SUN_DISTANCE_FACTOR
    center = (
        d[0] * distance,
        d[1] * distance,
        d[2] * distance - HORIZON_DROP,
    )
    unit_radius = distance * math.tan(math.radians(SUN_ANGLE_DEG))

    def disc(radius: float, center_color, edge_color):
        tris = []
        ring = []
        for i in range(SUN_SEGMENTS):
            a = 2.0 * math.pi * i / SUN_SEGMENTS
            ca, sa = math.cos(a) * radius, math.sin(a) * radius
            p = (
                center[0] + u[0] * ca + v[0] * sa,
                center[1] + u[1] * ca + v[1] * sa,
                center[2] + u[2] * ca + v[2] * sa,
            )
            ring.append((p, edge_color))
        for i in range(SUN_SEGMENTS):
            j = (i + 1) % SUN_SEGMENTS
            tris.append(((center, center_color), ring[i], ring[j]))
        return tris

    tris = disc(unit_radius * SUN_HALO_SCALE, SUN_HALO_COLOR, SUN_HALO_COLOR)
    tris.extend(disc(unit_radius, SUN_CORE_COLOR, SUN_EDGE_COLOR))
    return tris


def _cloud_triangles() -> list:
    """Flat cloud streaks near the horizon, built as pairs of slanted quads."""
    tris = []
    for azimuth_deg, elev_deg, width, height, color, tip in CLOUDS:
        az = math.radians(azimuth_deg)
        elev = math.radians(elev_deg)
        direction = (
            math.cos(elev) * math.cos(az),
            math.cos(elev) * math.sin(az),
            math.sin(elev),
        )
        d, u, v = _basis(direction)
        distance = DOME_RADIUS * 0.80
        cx = d[0] * distance
        cy = d[1] * distance
        cz = d[2] * distance - HORIZON_DROP

        def corner(du: float, dv: float, skew: float):
            return (
                cx + u[0] * du + v[0] * (dv + skew),
                cy + u[1] * du + v[1] * (dv + skew),
                cz + u[2] * du + v[2] * (dv + skew),
            )

        darker = (color[0] * 0.86, color[1] * 0.84, color[2] * 0.92, 1.0)
        lighter = (min(1.0, color[0] * 1.06), min(1.0, color[1] * 1.05), min(1.0, color[2] * 1.03), 1.0)
        half_w, half_h = width / 2.0, height / 2.0
        for layer, lift, shrink, shade in ((0, 0.0, 1.0, darker), (1, half_h * 0.9, 0.72, lighter)):
            du = half_w * shrink
            skew = tip * shrink / width
            p0 = corner(-du, -half_h * shrink + lift, skew)
            p1 = corner(du, -half_h * shrink + lift, -skew)
            p2 = corner(du, half_h * shrink + lift, -skew)
            p3 = corner(-du, half_h * shrink + lift, skew)
            tris.append(((p0, shade), (p1, shade), (p2, shade)))
            tris.append(((p0, shade), (p2, shade), (p3, shade)))
    return tris


def sky_triangles() -> list:
    """Return every gradient triangle of the sky in draw order (dome, clouds, sun)."""
    tris = _dome_triangles()
    tris.extend(_cloud_triangles())
    tris.extend(_sun_triangles())
    return tris


def build_sky(parent: NodePath) -> NodePath:
    """Build the sky mesh under `parent` and switch off lights, fog, and shaders on it."""
    sky = make_gradient_triangles("sky", sky_triangles())
    sky.reparentTo(parent)
    sky.setLightOff()
    sky.setShaderOff()
    sky.setFogOff()
    sky.setDepthTest(False)
    sky.setDepthWrite(False)
    sky.setTwoSided(True)
    sky.setBin("background", 0)
    return sky


def sun_world_position(distance: float = 1000.0) -> tuple[float, float, float]:
    """A point `distance` metres from the origin in the sun direction (for checks)."""
    return (
        SUN_DIRECTION.x * distance,
        SUN_DIRECTION.y * distance,
        SUN_DIRECTION.z * distance,
    )
