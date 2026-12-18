"""Small colored box meshes for simple scene props such as lamps and the city block."""

from __future__ import annotations

from panda3d.core import (
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    NodePath,
)

Color = tuple[float, float, float, float]
Point = tuple[float, float, float]
Size = tuple[float, float, float]


def _quad(verts, normals, colors, indices, p0, p1, p2, p3, normal, color):
    """Add a flat quad, flipping the winding so it faces `normal`."""
    ax, ay, az = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    bx, by, bz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
    cross = (ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx)
    if cross[0] * normal[0] + cross[1] * normal[1] + cross[2] * normal[2] < 0:
        p1, p3 = p3, p1
    base = len(verts)
    verts.extend((p0, p1, p2, p3))
    normals.extend((normal, normal, normal, normal))
    colors.extend((color, color, color, color))
    indices.extend((base, base + 1, base + 2, base, base + 2, base + 3))


def _add_box(verts, normals, colors, indices, center: Point, size: Size, color: Color) -> None:
    cx, cy, cz = center
    hx, hy, hz = size[0] / 2.0, size[1] / 2.0, size[2] / 2.0
    x0, x1 = cx - hx, cx + hx
    y0, y1 = cy - hy, cy + hy
    z0, z1 = cz - hz, cz + hz
    quads = [
        ((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1), (1, 0, 0)),
        ((x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0), (-1, 0, 0)),
        ((x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0), (0, 1, 0)),
        ((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1), (0, -1, 0)),
        ((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), (0, 0, 1)),
        ((x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (0, 0, -1)),
    ]
    for p0, p1, p2, p3, normal in quads:
        _quad(verts, normals, colors, indices, p0, p1, p2, p3, normal, color)


def make_boxes(name: str, boxes: list[tuple[Size, Color, Point]]) -> NodePath:
    """Return one NodePath with many colored boxes in a single mesh.

    Each item is `(size, color, center)`. One mesh for all boxes keeps the
    draw calls low.
    """
    verts: list[Point] = []
    normals: list[tuple[float, float, float]] = []
    colors: list[Color] = []
    indices: list[int] = []
    for size, color, center in boxes:
        _add_box(verts, normals, colors, indices, center, size, color)

    vdata = GeomVertexData(name, GeomVertexFormat.getV3n3c4(), Geom.UHStatic)
    writer = GeomVertexWriter(vdata, "vertex")
    normal_writer = GeomVertexWriter(vdata, "normal")
    color_writer = GeomVertexWriter(vdata, "color")
    for vertex, normal, color in zip(verts, normals, colors):
        writer.addData3f(*vertex)
        normal_writer.addData3f(*normal)
        color_writer.addData4f(*color)

    triangles = GeomTriangles(Geom.UHStatic)
    for i in range(0, len(indices), 3):
        triangles.addVertices(indices[i], indices[i + 1], indices[i + 2])
    triangles.closePrimitive()

    geom = Geom(vdata)
    geom.addPrimitive(triangles)
    node = GeomNode(name)
    node.addGeom(geom)
    return NodePath(node)


def make_box(name: str, size: Size, color: Color) -> NodePath:
    """Return a NodePath with one colored box, centered at the origin."""
    return make_boxes(name, [(size, color, (0.0, 0.0, 0.0))])
