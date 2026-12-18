"""Test scene: sky, flat ground, one GLB car model, one lamp, and simple lights."""

from __future__ import annotations

from dataclasses import dataclass

import gltf
from panda3d.core import (
    AmbientLight,
    CardMaker,
    DirectionalLight,
    GeomNode,
    GeomTriangles,
    GeomTrifans,
    GeomTristrips,
    NodePath,
)

from ..paths import asset_path
from .shapes import make_box

SKY_COLOR = (0.98, 0.71, 0.58, 1.0)
GROUND_HALF_SIZE = 4000.0
CAR_MODEL = ("models", "car.glb")


@dataclass
class TestScene:
    """Handles to the nodes of the test scene and its geometry counts."""

    ground: NodePath
    lamp: NodePath
    car_model: NodePath
    triangles: int


def count_triangles(root: NodePath) -> int:
    """Count triangles under `root` for triangle, strip, and fan meshes."""
    total = 0
    nodes = []
    if isinstance(root.node(), GeomNode):
        nodes.append(root.node())
    nodes.extend(np.node() for np in root.findAllMatches("**/+GeomNode"))
    for node in nodes:
        for geom in node.getGeoms():
            for prim in geom.getPrimitives():
                if isinstance(prim, GeomTriangles):
                    total += prim.getNumPrimitives()
                elif isinstance(prim, (GeomTristrips, GeomTrifans)):
                    total += max(0, prim.getNumVertices() - 2 * prim.getNumPrimitives())
    return total


def _build_lighting(render: NodePath) -> None:
    ambient = AmbientLight("ambient")
    ambient.setColor((0.55, 0.52, 0.58, 1.0))
    render.setLight(render.attachNewNode(ambient))

    sun = DirectionalLight("sun")
    sun.setColor((1.0, 0.94, 0.84, 1.0))
    sun_np = render.attachNewNode(sun)
    sun_np.setHpr(35, -55, 0)
    render.setLight(sun_np)


def _build_ground(render: NodePath) -> NodePath:
    card = CardMaker("ground")
    card.setFrame(-GROUND_HALF_SIZE, GROUND_HALF_SIZE, -GROUND_HALF_SIZE, GROUND_HALF_SIZE)
    card.setColor(0.30, 0.33, 0.37, 1.0)
    ground = render.attachNewNode(card.generate())
    ground.setName("ground")
    return ground


def _build_lamp(render: NodePath) -> NodePath:
    lamp = render.attachNewNode("lamp")
    parts = [
        ("lamp_base", (0.40, 0.40, 0.30), (0.16, 0.17, 0.20, 1.0), (0.0, 0.0, 0.15)),
        ("lamp_pole", (0.12, 0.12, 5.00), (0.22, 0.24, 0.28, 1.0), (0.0, 0.0, 2.50)),
        ("lamp_arm", (0.10, 1.10, 0.10), (0.22, 0.24, 0.28, 1.0), (0.0, 0.50, 4.95)),
        ("lamp_head", (0.34, 0.55, 0.14), (1.0, 0.90, 0.58, 1.0), (0.0, 0.95, 4.86)),
    ]
    for name, size, color, pos in parts:
        box = make_box(name, size, color)
        box.reparentTo(lamp)
        box.setPos(*pos)
    lamp.setPos(4.6, 4.2, 0.0)
    lamp.setHpr(230, 0, 0)
    return lamp


def _build_car_model(render: NodePath) -> NodePath:
    model = gltf.load_model(str(asset_path(*CAR_MODEL)))
    car = NodePath(model)
    car.reparentTo(render)
    car.setName("car_model")
    return car


def build_test_scene(showbase) -> TestScene:
    """Build the test scene under `showbase.render` and return its handles.

    The car model is returned unattached so the vehicle can parent it to the
    physics chassis.
    """
    render = showbase.render
    showbase.setBackgroundColor(*SKY_COLOR)

    _build_lighting(render)
    ground = _build_ground(render)
    car_model = _build_car_model(render)
    lamp = _build_lamp(render)

    triangles = count_triangles(render)
    return TestScene(ground=ground, lamp=lamp, car_model=car_model, triangles=triangles)
