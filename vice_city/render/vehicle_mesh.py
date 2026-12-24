"""Triangle mesh data for the player car and the traffic vehicles (pure Python).

Coordinates: X = right, Y = forward, Z = up; units are metres; the ground is
at z = 0. Every triangle keeps one flat color, so the same data feeds the
player car GLB generator (`tools/make_car_glb.py`) and the runtime traffic
meshes (`vice_city/render/models.py`) without any texture or PBR input.

Vehicle shapes are built from lofts: a list of cross-section rings along the
length of the car, joined by flat quads. That gives sloped hoods, windshields,
and tapered noses from plain triangles.
"""

from __future__ import annotations

Point = tuple[float, float, float]
Color = tuple[float, float, float, float]
Triangle = tuple[Point, Point, Point, Color]

# -- shared colours ----------------------------------------------------------

UNDERBODY = (0.07, 0.07, 0.09, 1.0)
TIRE = (0.045, 0.045, 0.055, 1.0)
RIM_DARK = (0.12, 0.13, 0.16, 1.0)
RIM_LIGHT = (0.80, 0.83, 0.90, 1.0)
HUB = (0.94, 0.34, 0.60, 1.0)
GLASS = (0.07, 0.12, 0.20, 1.0)
HEADLIGHT = (1.0, 0.95, 0.74, 1.0)
TAILLIGHT = (0.86, 0.08, 0.14, 1.0)
TAILLIGHT_BRIGHT = (1.0, 0.24, 0.34, 1.0)
PLATE = (0.90, 0.90, 0.86, 1.0)
CHROME = (0.62, 0.65, 0.72, 1.0)

PLAYER_BODY = (0.97, 0.22, 0.52, 1.0)  # hot pink hero car

PLAYER_WHEEL_RADIUS = 0.36
PLAYER_WHEEL_HALF_WIDTH = 0.13
PLAYER_WHEEL_CENTERS = (
    ("Wheel_FL", (-0.86, 1.38, PLAYER_WHEEL_RADIUS)),
    ("Wheel_FR", (0.86, 1.38, PLAYER_WHEEL_RADIUS)),
    ("Wheel_RL", (-0.86, -1.38, PLAYER_WHEEL_RADIUS)),
    ("Wheel_RR", (0.86, -1.38, PLAYER_WHEEL_RADIUS)),
)

SEDAN_WHEEL_RADIUS = 0.32
VAN_WHEEL_RADIUS = 0.34


# -- small vector helpers ----------------------------------------------------


def _sub(a: Point, b: Point) -> Point:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a: Point, b: Point) -> Point:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _dot(a: Point, b: Point) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _centroid(points: list[Point]) -> Point:
    n = float(len(points))
    return (
        sum(p[0] for p in points) / n,
        sum(p[1] for p in points) / n,
        sum(p[2] for p in points) / n,
    )


def shade(color: Color, factor: float) -> Color:
    """Return the RGB of a color scaled by `factor`, kept inside 0..1."""
    return (
        max(0.0, min(1.0, color[0] * factor)),
        max(0.0, min(1.0, color[1] * factor)),
        max(0.0, min(1.0, color[2] * factor)),
        color[3],
    )


# -- primitive builders ------------------------------------------------------


def add_tri(tris: list[Triangle], p0: Point, p1: Point, p2: Point, color: Color, hint: Point | None = None) -> None:
    """Add one triangle, flipping its winding when it does not face `hint`."""
    if hint is not None and _dot(_cross(_sub(p1, p0), _sub(p2, p0)), hint) < 0.0:
        p1, p2 = p2, p1
    tris.append((p0, p1, p2, color))


def add_quad(
    tris: list[Triangle],
    p0: Point,
    p1: Point,
    p2: Point,
    p3: Point,
    color: Color,
    hint: Point | None = None,
) -> None:
    """Add one flat quad (two triangles), flipped to face `hint` when given."""
    normal = _cross(_sub(p1, p0), _sub(p2, p0))
    if hint is not None and _dot(normal, hint) < 0.0:
        p1, p3 = p3, p1
    tris.append((p0, p1, p2, color))
    tris.append((p0, p2, p3, color))


def add_box(
    tris: list[Triangle],
    center: Point,
    size: Point,
    color: Color,
    skip: tuple[str, ...] = (),
) -> None:
    """Add an axis-aligned box. `skip` may list '+x', '-x', '+y', '-y', '+z', '-z'."""
    cx, cy, cz = center
    hx, hy, hz = size[0] / 2.0, size[1] / 2.0, size[2] / 2.0
    x0, x1 = cx - hx, cx + hx
    y0, y1 = cy - hy, cy + hy
    z0, z1 = cz - hz, cz + hz
    faces = (
        ("+x", (x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1), (1.0, 0.0, 0.0)),
        ("-x", (x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0), (-1.0, 0.0, 0.0)),
        ("+y", (x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0), (0.0, 1.0, 0.0)),
        ("-y", (x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1), (0.0, -1.0, 0.0)),
        ("+z", (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), (0.0, 0.0, 1.0)),
        ("-z", (x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (0.0, 0.0, -1.0)),
    )
    for name, p0, p1, p2, p3, hint in faces:
        if name in skip:
            continue
        add_quad(tris, p0, p1, p2, p3, color, hint)


def add_cylinder_x(
    tris: list[Triangle],
    center: Point,
    radius: float,
    half_width: float,
    color: Color,
    segments: int = 12,
    caps: bool = True,
) -> None:
    """Add a cylinder whose axis runs along X (wheels, hub caps)."""
    import math

    cx, cy, cz = center
    x0, x1 = cx - half_width, cx + half_width
    for i in range(segments):
        a0 = 2.0 * math.pi * i / segments
        a1 = 2.0 * math.pi * (i + 1) / segments
        y0, z0 = cy + radius * math.cos(a0), cz + radius * math.sin(a0)
        y1, z1 = cy + radius * math.cos(a1), cz + radius * math.sin(a1)
        mid = (a0 + a1) / 2.0
        hint = (0.0, math.cos(mid), math.sin(mid))
        add_quad(tris, (x0, y0, z0), (x1, y0, z0), (x1, y1, z1), (x0, y1, z1), color, hint)
        if caps:
            for x, sign in ((x0, -1.0), (x1, 1.0)):
                add_tri(tris, (x, cy, cz), (x, y0, z0), (x, y1, z1), color, (sign, 0.0, 0.0))


def add_loft(
    tris: list[Triangle],
    rings: list[list[Point]],
    colors: list,
    *,
    cap_start: Color | None = None,
    cap_end: Color | None = None,
    skip_edges: tuple[int, ...] = (),
) -> None:
    """Join cross-section rings with flat quads facing away from the loft axis.

    `colors` has one entry per gap between rings. Each entry is either one
    Color for the whole gap, or a list with one Color per edge of the ring.
    `cap_start` closes the first ring, `cap_end` closes the last ring.
    """
    for k in range(len(rings) - 1):
        ring_a, ring_b = rings[k], rings[k + 1]
        ca, cb = _centroid(ring_a), _centroid(ring_b)
        axis_mid = ((ca[0] + cb[0]) / 2.0, (ca[1] + cb[1]) / 2.0, (ca[2] + cb[2]) / 2.0)
        edge_colors = colors[k]
        for j in range(len(ring_a)):
            if j in skip_edges:
                continue
            j2 = (j + 1) % len(ring_a)
            p0, p1, p2, p3 = ring_a[j], ring_a[j2], ring_b[j2], ring_b[j]
            fx = (p0[0] + p1[0] + p2[0] + p3[0]) / 4.0
            fy = (p0[1] + p1[1] + p2[1] + p3[1]) / 4.0
            fz = (p0[2] + p1[2] + p2[2] + p3[2]) / 4.0
            hint = (fx - axis_mid[0], fy - axis_mid[1], fz - axis_mid[2])
            color = edge_colors[j] if isinstance(edge_colors, list) else edge_colors
            add_quad(tris, p0, p1, p2, p3, color, hint)
    if cap_start is not None and len(rings) > 1:
        ring = rings[0]
        c = _centroid(rings[0])
        other = _centroid(rings[1])
        hint = (c[0] - other[0], c[1] - other[1], c[2] - other[2])
        for j in range(len(ring)):
            add_tri(tris, c, ring[j], ring[(j + 1) % len(ring)], cap_start, hint)
    if cap_end is not None and len(rings) > 1:
        ring = rings[-1]
        c = _centroid(rings[-1])
        other = _centroid(rings[-2])
        hint = (c[0] - other[0], c[1] - other[1], c[2] - other[2])
        for j in range(len(ring)):
            add_tri(tris, c, ring[j], ring[(j + 1) % len(ring)], cap_end, hint)


def _section(y: float, wb: float, zb: float, wl: float, zl: float, wu: float, zu: float, wt: float, zt: float) -> list[Point]:
    """Eight-point car body ring at station `y`: bottom, lower sides, shoulders, top."""
    return [
        (-wb, y, zb), (wb, y, zb),
        (wl, y, zl), (wu, y, zu),
        (wt, y, zt), (-wt, y, zt),
        (-wu, y, zu), (-wl, y, zl),
    ]


def _canopy_ring(y: float, base_half: float, z_base: float, top_half: float, z_top: float) -> list[Point]:
    """Four-point cabin ring: bottom-left, bottom-right, top-right, top-left."""
    return [
        (-base_half, y, z_base), (base_half, y, z_base),
        (top_half, y, z_top), (-top_half, y, z_top),
    ]


def _body_edge_colors(body: Color) -> list[Color]:
    """One color per body ring edge: underbody, lower sides, sides, shoulders, top."""
    return [
        UNDERBODY,
        shade(body, 0.72),
        body,
        shade(body, 0.93),
        shade(body, 1.05),
        shade(body, 0.93),
        body,
        shade(body, 0.72),
    ]


def _add_wheel(
    tris: list[Triangle],
    center: Point,
    radius: float,
    half_width: float,
    *,
    segments: int = 12,
    spokes: int = 5,
    hub_color: Color = HUB,
) -> None:
    """Add one wheel around `center`: tire, dark rim disc, spokes, and hub cap."""
    import math

    cx, cy, cz = center
    add_cylinder_x(tris, center, radius, half_width, TIRE, segments=segments, caps=True)
    disc_half = half_width + 0.008
    add_cylinder_x(tris, center, radius * 0.68, disc_half, RIM_DARK, segments=segments, caps=True)
    add_cylinder_x(tris, center, radius * 0.22, disc_half + 0.006, hub_color, segments=max(6, segments // 2), caps=True)
    # Spokes on both outer faces, drawn as thin radial quads.
    inner = radius * 0.24
    outer = radius * 0.64
    width = radius * 0.16
    for side in (-1.0, 1.0):
        x = cx + side * (disc_half + 0.004)
        hint = (side, 0.0, 0.0)
        for k in range(spokes):
            a = 2.0 * math.pi * k / spokes
            ca, sa = math.cos(a), math.sin(a)
            pa, pb = -sa * width, ca * width
            p0 = (x, cy + ca * inner + pa, cz + sa * inner + pb)
            p1 = (x, cy + ca * inner - pa, cz + sa * inner - pb)
            p2 = (x, cy + ca * outer - pa, cz + sa * outer - pb)
            p3 = (x, cy + ca * outer + pa, cz + sa * outer + pb)
            add_quad(tris, p0, p1, p2, p3, RIM_LIGHT, hint)


# -- player car --------------------------------------------------------------


def _build_player_body(body: Color) -> list[Triangle]:
    tris: list[Triangle] = []
    sections = [
        # y,    wb,   zb,   wl,   zl,   wu,   zu,   wt,   zt
        (2.25, 0.62, 0.34, 0.74, 0.42, 0.70, 0.50, 0.56, 0.55),  # nose tip
        (2.10, 0.80, 0.28, 0.90, 0.38, 0.86, 0.56, 0.74, 0.64),
        (1.60, 0.88, 0.24, 0.95, 0.38, 0.90, 0.66, 0.80, 0.74),
        (0.95, 0.90, 0.23, 0.97, 0.40, 0.92, 0.74, 0.82, 0.82),
        (0.50, 0.90, 0.23, 0.98, 0.42, 0.93, 0.78, 0.84, 0.86),  # cowl
        (-0.75, 0.90, 0.23, 0.98, 0.44, 0.93, 0.82, 0.84, 0.90),  # doors
        (-1.55, 0.88, 0.25, 0.97, 0.44, 0.92, 0.80, 0.82, 0.88),  # rear haunch
        (-2.05, 0.82, 0.28, 0.93, 0.44, 0.86, 0.72, 0.78, 0.80),  # deck
        (-2.25, 0.68, 0.34, 0.82, 0.46, 0.70, 0.62, 0.66, 0.68),  # tail
    ]
    rings = [_section(*s) for s in sections]
    edges = _body_edge_colors(body)
    add_loft(
        tris,
        rings,
        [edges] * (len(rings) - 1),
        cap_start=shade(body, 0.92),
        cap_end=shade(body, 0.88),
    )

    # Canopy: glass sides and windshield, painted roof.
    canopy = [
        # y,     base,  z_base, top,  z_top
        (0.55, 0.80, 0.855, 0.60, 0.875),
        (0.05, 0.78, 0.875, 0.58, 1.27),  # windshield top
        (-0.62, 0.78, 0.89, 0.58, 1.29),  # roof rear
        (-1.25, 0.80, 0.87, 0.62, 0.90),  # rear window base
    ]
    canopy_rings = [_canopy_ring(*c) for c in canopy]
    add_loft(
        tris,
        canopy_rings,
        [
            [GLASS, GLASS, GLASS, GLASS],
            [GLASS, GLASS, body, GLASS],
            [GLASS, GLASS, GLASS, GLASS],
        ],
        cap_start=GLASS,
        cap_end=GLASS,
        skip_edges=(0,),
    )
    # Roof rails (thin painted strips along the top edges of the roof).
    for side in (-1.0, 1.0):
        add_box(tris, (side * 0.60, -0.285, 1.272), (0.05, 0.70, 0.05), body)

    # Front splitter, grille, side skirts, rear diffuser.
    add_box(tris, (0.0, 2.16, 0.215), (1.76, 0.34, 0.05), UNDERBODY)
    add_box(tris, (0.0, 2.272, 0.39), (0.96, 0.05, 0.12), UNDERBODY)
    for side in (-1.0, 1.0):
        add_box(tris, (side * 0.975, 0.05, 0.265), (0.05, 2.20, 0.11), UNDERBODY)
    add_box(tris, (0.0, -2.17, 0.285), (1.50, 0.20, 0.10), UNDERBODY)

    # Light strips: slim headlights and daytime lights at the nose.
    for side in (-1.0, 1.0):
        add_box(tris, (side * 0.50, 2.262, 0.505), (0.34, 0.055, 0.055), HEADLIGHT)
        add_box(tris, (side * 0.50, 2.270, 0.445), (0.22, 0.035, 0.024), HEADLIGHT)
        add_box(tris, (side * 0.30, 1.12, 0.805), (0.06, 0.42, 0.028), UNDERBODY)  # hood vents
        add_box(tris, (side * 0.28, -2.27, 0.33), (0.12, 0.10, 0.07), CHROME)  # exhaust tips
        # Side mirrors: a dark arm and a painted cap.
        add_box(tris, (side * 0.88, 0.42, 0.90), (0.10, 0.05, 0.045), UNDERBODY)
        add_box(tris, (side * 0.99, 0.40, 0.93), (0.16, 0.10, 0.085), body)

    # Full-width taillight bar, bright end blocks, and a plate.
    add_box(tris, (0.0, -2.262, 0.60), (1.28, 0.05, 0.075), TAILLIGHT)
    for side in (-1.0, 1.0):
        add_box(tris, (side * 0.60, -2.268, 0.60), (0.20, 0.055, 0.11), TAILLIGHT_BRIGHT)
    add_box(tris, (0.0, -2.285, 0.46), (0.40, 0.03, 0.11), PLATE)

    # Rear wing on two supports with end plates.
    add_box(tris, (0.0, -1.98, 1.05), (1.72, 0.34, 0.055), shade(body, 0.85))
    for side in (-1.0, 1.0):
        add_box(tris, (side * 0.55, -2.02, 0.935), (0.07, 0.14, 0.20), shade(body, 0.70))
        add_box(tris, (side * 0.86, -1.98, 1.045), (0.045, 0.36, 0.15), shade(body, 0.55))
    return tris


def _build_player_wheel() -> list[Triangle]:
    """Wheel mesh around its own center (the GLB wheel node sits at the hub)."""
    tris: list[Triangle] = []
    _add_wheel(
        tris,
        (0.0, 0.0, 0.0),
        PLAYER_WHEEL_RADIUS,
        PLAYER_WHEEL_HALF_WIDTH,
        segments=14,
        spokes=5,
    )
    return tris


def build_player_car_parts(body_color: Color = PLAYER_BODY) -> dict:
    """Return body triangles, the shared wheel mesh, wheel centers, and triangle count."""
    body = _build_player_body(body_color)
    wheel = _build_player_wheel()
    return {
        "body": body,
        "wheel": wheel,
        "wheel_centers": PLAYER_WHEEL_CENTERS,
        "triangles": len(body) + len(PLAYER_WHEEL_CENTERS) * len(wheel),
    }


# -- traffic cars ------------------------------------------------------------


def _traffic_wheel_disc(
    tris: list[Triangle],
    center: Point,
    radius: float,
    half_width: float,
) -> None:
    _add_wheel(tris, center, radius, half_width, segments=10, spokes=4, hub_color=RIM_LIGHT)


def _build_sedan(body: Color) -> list[Triangle]:
    tris: list[Triangle] = []
    sections = [
        (2.20, 0.66, 0.34, 0.74, 0.42, 0.72, 0.62, 0.62, 0.68),
        (1.95, 0.80, 0.28, 0.86, 0.40, 0.84, 0.72, 0.76, 0.82),
        (0.95, 0.84, 0.27, 0.88, 0.40, 0.86, 0.78, 0.80, 0.86),  # cowl
        (-1.20, 0.84, 0.27, 0.88, 0.40, 0.86, 0.78, 0.80, 0.86),  # rear deck
        (-1.95, 0.80, 0.28, 0.86, 0.40, 0.84, 0.72, 0.76, 0.82),
        (-2.20, 0.66, 0.34, 0.74, 0.42, 0.72, 0.62, 0.62, 0.68),
    ]
    rings = [_section(*s) for s in sections]
    edges = _body_edge_colors(body)
    add_loft(tris, rings, [edges] * (len(rings) - 1), cap_start=shade(body, 0.92), cap_end=shade(body, 0.88))

    canopy = [
        (0.95, 0.78, 0.845, 0.62, 0.86),
        (0.35, 0.76, 0.86, 0.60, 1.38),
        (-0.65, 0.76, 0.86, 0.60, 1.40),
        (-1.20, 0.78, 0.845, 0.62, 0.88),
    ]
    add_loft(
        tris,
        [_canopy_ring(*c) for c in canopy],
        [
            [GLASS, GLASS, GLASS, GLASS],
            [GLASS, GLASS, body, GLASS],
            [GLASS, GLASS, GLASS, GLASS],
        ],
        cap_start=GLASS,
        cap_end=GLASS,
        skip_edges=(0,),
    )

    # Bumpers, grille, lights, mirrors.
    add_box(tris, (0.0, 2.235, 0.42), (1.66, 0.13, 0.18), shade(body, 0.55))
    add_box(tris, (0.0, -2.235, 0.42), (1.66, 0.13, 0.18), shade(body, 0.55))
    add_box(tris, (0.0, 2.235, 0.62), (0.78, 0.06, 0.12), UNDERBODY)
    for side in (-1.0, 1.0):
        add_box(tris, (side * 0.52, 2.215, 0.70), (0.34, 0.07, 0.09), HEADLIGHT)
        add_box(tris, (side * 0.52, -2.215, 0.70), (0.34, 0.07, 0.09), TAILLIGHT)
        add_box(tris, (side * 0.93, 0.86, 0.955), (0.12, 0.08, 0.07), shade(body, 0.70))
    add_box(tris, (0.0, -2.245, 0.50), (0.36, 0.03, 0.10), PLATE)
    return tris


def _build_van(body: Color) -> list[Triangle]:
    tris: list[Triangle] = []
    sections = [
        (2.40, 0.78, 0.36, 0.86, 0.48, 0.84, 0.72, 0.72, 0.82),  # nose
        (2.05, 0.90, 0.30, 0.96, 0.48, 0.92, 0.98, 0.82, 1.08),  # windshield base
        (1.70, 0.92, 0.30, 0.97, 0.50, 0.94, 1.88, 0.80, 2.00),  # roof front
        (-2.30, 0.92, 0.30, 0.97, 0.50, 0.94, 1.88, 0.80, 2.00),  # roof rear
        (-2.45, 0.84, 0.36, 0.90, 0.50, 0.88, 1.82, 0.76, 1.92),  # tail
    ]
    rings = [_section(*s) for s in sections]
    edges = _body_edge_colors(body)
    glass_top = list(edges)
    glass_top[4] = GLASS  # windshield: top edge of the gap between rings 1 and 2
    add_loft(
        tris,
        rings,
        [edges, edges, glass_top, edges],
        cap_start=shade(body, 0.92),
        cap_end=shade(body, 0.88),
    )
    # Side glass bands and the rear window, slightly proud of the body.
    for side in (-1.0, 1.0):
        add_box(tris, (side * 0.955, -0.20, 1.46), (0.04, 2.20, 0.50), GLASS)
        add_box(tris, (side * 0.955, 1.25, 1.44), (0.04, 0.52, 0.44), GLASS)
        add_box(tris, (side * 0.975, 1.80, 1.20), (0.12, 0.07, 0.18), shade(body, 0.60))  # mirrors
    add_box(tris, (0.0, -2.437, 1.42), (1.18, 0.04, 0.48), GLASS)

    # Bumpers, grille, lights, plate.
    add_box(tris, (0.0, 2.415, 0.40), (1.74, 0.10, 0.16), UNDERBODY)
    add_box(tris, (0.0, -2.475, 0.40), (1.70, 0.10, 0.16), UNDERBODY)
    add_box(tris, (0.0, 2.405, 0.54), (0.94, 0.05, 0.10), UNDERBODY)
    for side in (-1.0, 1.0):
        add_box(tris, (side * 0.48, 2.395, 0.69), (0.28, 0.06, 0.10), HEADLIGHT)
        add_box(tris, (side * 0.74, -2.445, 0.86), (0.12, 0.05, 0.32), TAILLIGHT)
    add_box(tris, (0.0, -2.50, 0.55), (0.36, 0.03, 0.10), PLATE)
    return tris


def _build_hatchback(body: Color) -> list[Triangle]:
    """Small city hatchback: short body, tall cabin, near-vertical hatch glass."""
    tris: list[Triangle] = []
    sections = [
        (1.95, 0.62, 0.32, 0.72, 0.40, 0.70, 0.58, 0.60, 0.64),  # nose
        (1.72, 0.78, 0.26, 0.84, 0.38, 0.82, 0.68, 0.74, 0.74),  # hood front
        (0.85, 0.82, 0.25, 0.86, 0.38, 0.84, 0.76, 0.78, 0.84),  # cowl
        (-1.25, 0.82, 0.25, 0.86, 0.38, 0.84, 0.78, 0.78, 0.86),  # rear deck start
        (-1.78, 0.78, 0.27, 0.84, 0.40, 0.82, 0.78, 0.74, 0.86),  # tail top
        (-1.95, 0.66, 0.34, 0.74, 0.44, 0.72, 0.68, 0.64, 0.74),  # tail bumper
    ]
    rings = [_section(*s) for s in sections]
    edges = _body_edge_colors(body)
    add_loft(tris, rings, [edges] * (len(rings) - 1), cap_start=shade(body, 0.92), cap_end=shade(body, 0.88))
    canopy = [
        (0.85, 0.76, 0.835, 0.62, 0.85),
        (0.25, 0.75, 0.845, 0.60, 1.38),
        (-0.75, 0.75, 0.85, 0.60, 1.40),
        (-1.20, 0.77, 0.845, 0.64, 1.36),
        (-1.70, 0.78, 0.845, 0.68, 1.00),  # hatch glass base
    ]
    add_loft(
        tris,
        [_canopy_ring(*c) for c in canopy],
        [
            [GLASS, GLASS, GLASS, GLASS],
            [GLASS, GLASS, body, GLASS],
            [GLASS, GLASS, body, GLASS],
            [GLASS, GLASS, GLASS, GLASS],
        ],
        cap_start=GLASS,
        cap_end=GLASS,
        skip_edges=(0,),
    )
    add_box(tris, (0.0, 1.955, 0.40), (1.60, 0.12, 0.18), shade(body, 0.55))  # bumpers
    add_box(tris, (0.0, -1.955, 0.40), (1.58, 0.12, 0.18), shade(body, 0.55))
    add_box(tris, (0.0, 1.955, 0.60), (0.76, 0.05, 0.10), UNDERBODY)  # grille
    add_box(tris, (0.0, -1.62, 1.40), (1.16, 0.16, 0.045), shade(body, 0.85))  # roof spoiler
    for side in (-1.0, 1.0):
        add_box(tris, (side * 0.50, 1.925, 0.66), (0.32, 0.06, 0.09), HEADLIGHT)
        add_box(tris, (side * 0.58, -1.945, 0.82), (0.14, 0.05, 0.26), TAILLIGHT)
        add_box(tris, (side * 0.90, 0.78, 0.94), (0.11, 0.07, 0.07), shade(body, 0.70))  # mirrors
    add_box(tris, (0.0, -1.965, 0.50), (0.36, 0.03, 0.10), PLATE)
    return tris


def _build_pickup(body: Color) -> list[Triangle]:
    """Pickup truck: tall hood and cab, open cargo bed with side walls and tailgate."""
    tris: list[Triangle] = []
    sections = [
        (2.55, 0.72, 0.44, 0.86, 0.54, 0.84, 0.86, 0.72, 0.92),  # nose
        (2.30, 0.90, 0.36, 0.96, 0.52, 0.94, 0.94, 0.84, 1.02),  # hood front
        (1.30, 0.94, 0.34, 1.00, 0.52, 0.96, 1.02, 0.88, 1.06),  # cowl
        (0.95, 0.94, 0.34, 1.00, 0.52, 0.96, 1.06, 0.90, 1.08),  # windshield base
        (-0.30, 0.94, 0.34, 1.00, 0.52, 0.96, 1.06, 0.90, 1.08),  # cab rear
    ]
    rings = [_section(*s) for s in sections]
    edges = _body_edge_colors(body)
    add_loft(tris, rings, [edges] * (len(rings) - 1), cap_start=shade(body, 0.92), cap_end=shade(body, 0.88))
    canopy = [
        (0.95, 0.88, 1.045, 0.74, 1.06),
        (0.45, 0.86, 1.06, 0.72, 1.72),
        (-0.25, 0.86, 1.06, 0.72, 1.74),
        (-0.42, 0.88, 1.045, 0.74, 1.10),
    ]
    add_loft(
        tris,
        [_canopy_ring(*c) for c in canopy],
        [
            [GLASS, GLASS, GLASS, GLASS],
            [GLASS, GLASS, body, GLASS],
            [GLASS, GLASS, GLASS, GLASS],
        ],
        cap_start=GLASS,
        cap_end=GLASS,
        skip_edges=(0,),
    )
    # Cargo bed: floor, two side walls, front wall, tailgate.
    add_box(tris, (0.0, -1.43, 0.56), (1.88, 2.26, 0.10), UNDERBODY)
    for side in (-1.0, 1.0):
        add_box(tris, (side * 0.94, -1.43, 0.95), (0.12, 2.26, 0.72), body)
    add_box(tris, (0.0, -0.36, 0.95), (1.76, 0.12, 0.72), body)
    add_box(tris, (0.0, -2.56, 0.95), (1.76, 0.12, 0.72), shade(body, 0.80))
    # Bumpers, grille, lights, mirrors, plate.
    add_box(tris, (0.0, 2.58, 0.50), (1.84, 0.12, 0.22), UNDERBODY)
    add_box(tris, (0.0, -2.68, 0.50), (1.88, 0.14, 0.22), UNDERBODY)
    add_box(tris, (0.0, 2.58, 0.76), (0.98, 0.06, 0.22), shade(body, 0.55))
    for side in (-1.0, 1.0):
        add_box(tris, (side * 0.52, 2.55, 0.90), (0.30, 0.07, 0.12), HEADLIGHT)
        add_box(tris, (side * 0.74, -2.625, 0.86), (0.20, 0.05, 0.34), TAILLIGHT)
        add_box(tris, (side * 0.98, 0.90, 1.20), (0.12, 0.08, 0.14), shade(body, 0.70))  # mirrors
    add_box(tris, (0.0, -2.77, 0.60), (0.38, 0.03, 0.12), PLATE)
    return tris


def _build_suv(body: Color) -> list[Triangle]:
    """SUV: tall wagon body, long roof, roof rails, tall tailgate glass, lower cladding."""
    tris: list[Triangle] = []
    sections = [
        (2.30, 0.74, 0.42, 0.86, 0.50, 0.84, 0.90, 0.74, 0.96),  # nose
        (2.05, 0.90, 0.36, 0.97, 0.50, 0.94, 1.00, 0.84, 1.06),  # hood front
        (1.15, 0.94, 0.35, 0.99, 0.50, 0.96, 1.08, 0.90, 1.12),  # cowl
        (-1.70, 0.94, 0.35, 0.99, 0.50, 0.96, 1.08, 0.90, 1.12),  # rear deck
        (-2.20, 0.88, 0.38, 0.94, 0.52, 0.92, 1.06, 0.82, 1.10),  # tail top
        (-2.35, 0.76, 0.44, 0.86, 0.54, 0.84, 1.00, 0.72, 1.04),  # tail bumper
    ]
    rings = [_section(*s) for s in sections]
    edges = _body_edge_colors(body)
    add_loft(tris, rings, [edges] * (len(rings) - 1), cap_start=shade(body, 0.92), cap_end=shade(body, 0.88))
    canopy = [
        (1.15, 0.88, 1.085, 0.76, 1.10),
        (0.55, 0.86, 1.10, 0.74, 1.80),
        (-0.85, 0.86, 1.10, 0.74, 1.82),
        (-1.80, 0.88, 1.085, 0.76, 1.76),
        (-2.15, 0.88, 1.08, 0.78, 1.22),  # tall tailgate glass
    ]
    add_loft(
        tris,
        [_canopy_ring(*c) for c in canopy],
        [
            [GLASS, GLASS, GLASS, GLASS],
            [GLASS, GLASS, body, GLASS],
            [GLASS, GLASS, body, GLASS],
            [GLASS, GLASS, GLASS, GLASS],
        ],
        cap_start=GLASS,
        cap_end=GLASS,
        skip_edges=(0,),
    )
    for side in (-1.0, 1.0):
        add_box(tris, (side * 0.72, -0.45, 1.84), (0.05, 2.40, 0.05), UNDERBODY)  # roof rails
        add_box(tris, (side * 0.88, 0.90, 1.22), (0.12, 0.08, 0.12), shade(body, 0.70))  # mirrors
        add_box(tris, (side * 0.98, 0.0, 0.40), (0.05, 2.90, 0.16), UNDERBODY)  # lower cladding
        add_box(tris, (side * 0.60, 2.37, 0.92), (0.34, 0.06, 0.10), HEADLIGHT)
        add_box(tris, (side * 0.70, -2.37, 1.00), (0.16, 0.05, 0.30), TAILLIGHT)
    add_box(tris, (0.0, 2.32, 0.52), (1.76, 0.12, 0.22), UNDERBODY)  # front bumper
    add_box(tris, (0.0, -2.37, 0.52), (1.76, 0.12, 0.22), UNDERBODY)  # rear bumper
    add_box(tris, (0.0, 2.39, 0.76), (0.94, 0.05, 0.18), shade(body, 0.55))  # grille
    add_box(tris, (0.0, -2.37, 0.70), (0.38, 0.03, 0.11), PLATE)
    return tris


def _build_sports(body: Color) -> list[Triangle]:
    """Low, wide sports coupe: long hood, fastback glass, rear wing, splitter."""
    tris: list[Triangle] = []
    sections = [
        (2.20, 0.66, 0.28, 0.84, 0.36, 0.82, 0.48, 0.66, 0.52),  # nose
        (1.95, 0.88, 0.24, 0.98, 0.36, 0.96, 0.56, 0.84, 0.62),  # hood front
        (0.95, 0.90, 0.22, 0.99, 0.36, 0.96, 0.64, 0.86, 0.70),  # cowl
        (-1.05, 0.90, 0.22, 0.99, 0.36, 0.96, 0.66, 0.86, 0.72),  # rear deck
        (-1.95, 0.86, 0.24, 0.96, 0.38, 0.94, 0.66, 0.80, 0.74),
        (-2.20, 0.68, 0.30, 0.82, 0.40, 0.80, 0.58, 0.64, 0.62),  # tail
    ]
    rings = [_section(*s) for s in sections]
    edges = _body_edge_colors(body)
    add_loft(tris, rings, [edges] * (len(rings) - 1), cap_start=shade(body, 0.92), cap_end=shade(body, 0.88))
    canopy = [
        (0.95, 0.80, 0.685, 0.62, 0.70),
        (0.20, 0.78, 0.70, 0.58, 1.14),
        (-0.55, 0.78, 0.705, 0.56, 1.22),
        (-1.45, 0.80, 0.705, 0.58, 0.86),
        (-1.95, 0.82, 0.725, 0.66, 0.75),  # fastback glass base
    ]
    add_loft(
        tris,
        [_canopy_ring(*c) for c in canopy],
        [
            [GLASS, GLASS, GLASS, GLASS],
            [GLASS, GLASS, body, GLASS],
            [GLASS, GLASS, GLASS, GLASS],
            [GLASS, GLASS, GLASS, GLASS],
        ],
        cap_start=GLASS,
        cap_end=GLASS,
        skip_edges=(0,),
    )
    # Rear wing on two supports with end plates.
    add_box(tris, (0.0, -1.88, 0.99), (1.78, 0.30, 0.05), shade(body, 0.85))
    for side in (-1.0, 1.0):
        add_box(tris, (side * 0.58, -1.88, 0.85), (0.06, 0.12, 0.24), shade(body, 0.70))
        add_box(tris, (side * 0.89, -1.88, 1.00), (0.04, 0.32, 0.14), shade(body, 0.55))
        add_box(tris, (side * 0.93, 0.0, 0.26), (0.05, 2.10, 0.10), UNDERBODY)  # side skirts
        add_box(tris, (side * 0.975, -0.55, 0.50), (0.05, 0.42, 0.14), UNDERBODY)  # side intakes
        add_box(tris, (side * 0.84, 0.55, 0.75), (0.14, 0.05, 0.05), UNDERBODY)  # mirror arms
        add_box(tris, (side * 0.95, 0.53, 0.77), (0.13, 0.09, 0.075), body)  # mirror caps
        add_box(tris, (side * 0.28, -2.21, 0.33), (0.12, 0.10, 0.07), CHROME)  # exhaust tips
        add_box(tris, (side * 0.55, 2.215, 0.445), (0.30, 0.05, 0.055), HEADLIGHT)
    add_box(tris, (0.0, 2.14, 0.20), (1.84, 0.34, 0.05), UNDERBODY)  # front splitter
    add_box(tris, (0.0, 2.21, 0.36), (0.86, 0.05, 0.09), UNDERBODY)  # grille
    add_box(tris, (0.0, -2.14, 0.26), (1.50, 0.20, 0.10), UNDERBODY)  # rear diffuser
    add_box(tris, (0.0, -2.22, 0.58), (1.18, 0.05, 0.07), TAILLIGHT)  # taillight bar
    add_box(tris, (0.0, -2.235, 0.46), (0.38, 0.03, 0.10), PLATE)
    return tris


TRAFFIC_STYLES = ("sedan", "hatchback", "van", "pickup", "suv", "sports")

# Wheel radius, wheel half-width, wheel track (half of it on each side), and axle offset.
TRAFFIC_SPECS = {
    "sedan": {"wheel_radius": SEDAN_WHEEL_RADIUS, "half_width": 0.11, "track": 0.80, "axle_y": 1.35},
    "hatchback": {"wheel_radius": 0.30, "half_width": 0.105, "track": 0.77, "axle_y": 1.22},
    "van": {"wheel_radius": VAN_WHEEL_RADIUS, "half_width": 0.12, "track": 0.86, "axle_y": 1.55},
    "pickup": {"wheel_radius": 0.38, "half_width": 0.13, "track": 0.88, "axle_y": 1.66},
    "suv": {"wheel_radius": 0.37, "half_width": 0.125, "track": 0.86, "axle_y": 1.42},
    "sports": {"wheel_radius": 0.33, "half_width": 0.135, "track": 0.86, "axle_y": 1.36},
}

_TRAFFIC_BUILDERS = {
    "sedan": _build_sedan,
    "hatchback": _build_hatchback,
    "van": _build_van,
    "pickup": _build_pickup,
    "suv": _build_suv,
    "sports": _build_sports,
}


def build_traffic_parts(style: str, body_color: Color) -> dict:
    """Return body and axle triangle lists for one traffic car style.

    Axle meshes are in axle-local space: the two wheels sit at x = ±track/2 with
    the hub at the local origin. The runtime places the front axle at
    `(0, axle_front_y, wheel_radius)` and the rear axle at `(0, axle_rear_y, wheel_radius)`.
    """
    builder = _TRAFFIC_BUILDERS.get(style)
    if builder is None:
        raise ValueError(f"Unknown traffic car style: {style}")
    spec = TRAFFIC_SPECS[style]
    body_tris = builder(body_color)
    radius, half_width = spec["wheel_radius"], spec["half_width"]
    track, axle_y = spec["track"], spec["axle_y"]
    front: list[Triangle] = []
    rear: list[Triangle] = []
    for side in (-1.0, 1.0):
        _traffic_wheel_disc(front, (side * track, 0.0, 0.0), radius, half_width)
        _traffic_wheel_disc(rear, (side * track, 0.0, 0.0), radius, half_width)
    parts = {
        "body": body_tris,
        "front_axle": front,
        "rear_axle": rear,
        "axle_y": (axle_y, -axle_y),
        "wheel_radius": radius,
    }
    parts["triangles"] = len(body_tris) + len(front) + len(rear)
    return parts


def traffic_triangles(style: str) -> int:
    """Return the triangle count of one traffic car style."""
    return build_traffic_parts(style, (1.0, 1.0, 1.0, 1.0))["triangles"]
