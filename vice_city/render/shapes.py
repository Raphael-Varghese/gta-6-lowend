"""Small colored meshes built from flat float arrays: boxes, face lists, gradients.

`make_boxes` writes one flat float array (position, normal, RGBA colour) per
vertex and hands it to Panda3D in one call. That keeps a 100 m city chunk under
about 2.5 ms to build and keeps the geometry in one mesh (one draw call).
`make_triangles` and `make_gradient_triangles` use the same vertex format for
procedural models (traffic cars, people) and the sky dome.
"""

from __future__ import annotations

import math
from array import array

from panda3d.core import (
    Geom,
    GeomEnums,
    GeomNode,
    GeomTriangles,
    GeomVertexArrayFormat,
    GeomVertexData,
    GeomVertexFormat,
    InternalName,
    NodePath,
)

Color = tuple[float, float, float, float]
Point = tuple[float, float, float]
Size = tuple[float, float, float]
Triangle = tuple[Point, Point, Point, Color]
GradientTriangle = tuple[tuple[Point, Color], tuple[Point, Color], tuple[Point, Color]]

_VERTEX_FORMAT: GeomVertexFormat | None = None


def _vertex_format() -> GeomVertexFormat:
    """One interleaved array: vertex (3f), normal (3f), colour (4f) = 40 bytes."""
    global _VERTEX_FORMAT
    if _VERTEX_FORMAT is None:
        array_format = GeomVertexArrayFormat()
        array_format.addColumn(InternalName.make("vertex"), 3, Geom.NT_float32, Geom.C_other)
        array_format.addColumn(InternalName.make("normal"), 3, Geom.NT_float32, Geom.C_other)
        array_format.addColumn(InternalName.make("color"), 4, Geom.NT_float32, Geom.C_color)
        vertex_format = GeomVertexFormat()
        vertex_format.addArray(array_format)
        _VERTEX_FORMAT = GeomVertexFormat.registerFormat(vertex_format)
    return _VERTEX_FORMAT


def make_geom(name: str, verts: list[float]) -> NodePath:
    """Build one GeomNode from a flat float list: x, y, z, nx, ny, nz, r, g, b, a."""
    num_verts = len(verts) // 10
    vdata = GeomVertexData(name, _vertex_format(), GeomEnums.UHStatic)
    vdata.uncleanSetNumRows(num_verts)
    vdata.modifyArray(0).modifyHandle().setData(array("f", verts).tobytes())

    triangles = GeomTriangles(GeomEnums.UHStatic)
    triangles.setNonindexedVertices(0, num_verts)

    geom = Geom(vdata)
    geom.addPrimitive(triangles)
    node = GeomNode(name)
    node.addGeom(geom)
    return NodePath(node)


def face_normal(p0: Point, p1: Point, p2: Point) -> Point:
    """Return the unit normal of a triangle; a flat +Z normal for degenerate ones."""
    ax, ay, az = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    bx, by, bz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
    nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    if length < 1e-12:
        return (0.0, 0.0, 1.0)
    return (nx / length, ny / length, nz / length)


def make_boxes(name: str, boxes: list[tuple[Size, Color, Point]]) -> NodePath:
    """Return one NodePath with many colored boxes in a single non-indexed mesh.

    Each item is `(size, color, center)`. Safe to call from a worker thread as
    long as the returned NodePath is only attached to the scene graph later on
    the main thread.
    """
    verts: list[float] = []
    extend = verts.extend
    for size, color, center in boxes:
        cx, cy, cz = center
        hx, hy, hz = size[0] / 2.0, size[1] / 2.0, size[2] / 2.0
        x0, x1 = cx - hx, cx + hx
        y0, y1 = cy - hy, cy + hy
        z0, z1 = cz - hz, cz + hz
        r, g, b, a = color
        faces = (
            # +X
            ((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1), 1.0, 0.0, 0.0),
            # -X
            ((x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0), -1.0, 0.0, 0.0),
            # +Y
            ((x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0), 0.0, 1.0, 0.0),
            # -Y
            ((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1), 0.0, -1.0, 0.0),
            # +Z
            ((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), 0.0, 0.0, 1.0),
            # -Z
            ((x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0), 0.0, 0.0, -1.0),
        )
        for p0, p1, p2, p3, nx, ny, nz in faces:
            extend(
                (
                    p0[0], p0[1], p0[2], nx, ny, nz, r, g, b, a,
                    p1[0], p1[1], p1[2], nx, ny, nz, r, g, b, a,
                    p2[0], p2[1], p2[2], nx, ny, nz, r, g, b, a,
                    p0[0], p0[1], p0[2], nx, ny, nz, r, g, b, a,
                    p2[0], p2[1], p2[2], nx, ny, nz, r, g, b, a,
                    p3[0], p3[1], p3[2], nx, ny, nz, r, g, b, a,
                )
            )
    return make_geom(name, verts)


def make_triangles(name: str, triangles: list[Triangle]) -> NodePath:
    """Return one flat-shaded mesh from triangles with one color per triangle."""
    verts: list[float] = []
    extend = verts.extend
    for p0, p1, p2, color in triangles:
        nx, ny, nz = face_normal(p0, p1, p2)
        r, g, b, a = color
        for px, py, pz in (p0, p1, p2):
            extend((px, py, pz, nx, ny, nz, r, g, b, a))
    return make_geom(name, verts)


def make_gradient_triangles(name: str, triangles: list[GradientTriangle]) -> NodePath:
    """Return one mesh from triangles with a color per corner (for smooth sky gradients)."""
    verts: list[float] = []
    extend = verts.extend
    for (p0, c0), (p1, c1), (p2, c2) in triangles:
        nx, ny, nz = face_normal(p0, p1, p2)
        for (px, py, pz), (r, g, b, a) in ((p0, c0), (p1, c1), (p2, c2)):
            extend((px, py, pz, nx, ny, nz, r, g, b, a))
    return make_geom(name, verts)


def make_box(name: str, size: Size, color: Color) -> NodePath:
    """Return a NodePath with one colored box, centered at the origin."""
    return make_boxes(name, [(size, color, (0.0, 0.0, 0.0))])
