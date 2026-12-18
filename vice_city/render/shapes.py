"""Small colored box meshes for simple scene props such as the lamp."""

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


def _quad(verts, normals, indices, p0, p1, p2, p3, normal):
    """Add a flat quad, flipping the winding so it faces `normal`."""
    ax, ay, az = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    bx, by, bz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
    cross = (ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx)
    if cross[0] * normal[0] + cross[1] * normal[1] + cross[2] * normal[2] < 0:
        p1, p3 = p3, p1
    base = len(verts)
    verts.extend((p0, p1, p2, p3))
    normals.extend((normal, normal, normal, normal))
    indices.extend((base, base + 1, base + 2, base, base + 2, base + 3))


def make_box(name: str, size: tuple[float, float, float], color: tuple[float, float, float, float]) -> NodePath:
    """Return a NodePath with one colored box, centered at the origin."""
    hx, hy, hz = size[0] / 2.0, size[1] / 2.0, size[2] / 2.0
    quads = [
        ((hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz), (hx, -hy, hz), (1, 0, 0)),
        ((-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz), (-1, 0, 0)),
        ((-hx, hy, -hz), (-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz), (0, 1, 0)),
        ((-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz), (0, -1, 0)),
        ((-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz), (0, 0, 1)),
        ((-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz), (hx, -hy, -hz), (0, 0, -1)),
    ]

    verts: list[tuple[float, float, float]] = []
    normals: list[tuple[float, float, float]] = []
    indices: list[int] = []
    for p0, p1, p2, p3, normal in quads:
        _quad(verts, normals, indices, p0, p1, p2, p3, normal)

    vdata = GeomVertexData(name, GeomVertexFormat.getV3n3c4(), Geom.UHStatic)
    writer = GeomVertexWriter(vdata, "vertex")
    normal_writer = GeomVertexWriter(vdata, "normal")
    color_writer = GeomVertexWriter(vdata, "color")
    for vertex, normal in zip(verts, normals):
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
