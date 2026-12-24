"""Runtime-built traffic car meshes with spinning wheel axles.

Geometry comes from `vehicle_mesh.py` (pure triangle data), so traffic cars use
the same lofted bodies as the player car without GLB files. Each car has three
meshes: body, front axle (two wheels), and rear axle (two wheels). The axles
are single nodes, so spinning both wheels costs one rotation per axle.
"""

from __future__ import annotations

from panda3d.core import NodePath

from . import vehicle_mesh
from .shapes import make_triangles

AXLE_NAMES = ("axle_front", "axle_rear")


def build_traffic_car(name: str, body_color, style: str = "sedan") -> NodePath:
    """Return one traffic car in local space: +Y forward, wheels on z = 0."""
    parts = vehicle_mesh.build_traffic_parts(style, body_color)
    root = NodePath(name)
    body = make_triangles("body", parts["body"])
    body.reparentTo(root)
    radius = float(parts["wheel_radius"])
    for axle_name, part_key, axle_y in zip(AXLE_NAMES, ("front_axle", "rear_axle"), parts["axle_y"]):
        axle = make_triangles(axle_name, parts[part_key])
        axle.reparentTo(root)
        axle.setPos(0.0, float(axle_y), radius)
    root.setPythonTag("wheel_radius", radius)
    root.setPythonTag("style", style)
    return root
