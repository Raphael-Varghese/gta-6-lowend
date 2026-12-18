"""Stage 2 (M1) test scene: sky, flat ground, one GLB car, one lamp, and a camera."""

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
    TextNode,
)
from direct.gui.OnscreenText import OnscreenText

from .. import APP_NAME, __stage__, __version__
from ..paths import asset_path
from .shapes import make_box

SKY_COLOR = (0.98, 0.71, 0.58, 1.0)
GROUND_HALF_SIZE = 150.0
CAR_MODEL = ("models", "car.glb")


@dataclass
class TestScene:
    """Handles to the nodes of the test scene and its geometry counts."""

    ground: NodePath
    car: NodePath
    lamp: NodePath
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


def _build_car(render: NodePath) -> NodePath:
    model = gltf.load_model(str(asset_path(*CAR_MODEL)))
    car = NodePath(model)
    car.reparentTo(render)
    car.setName("car")
    car.setPos(0.0, 0.0, 0.0)
    return car


def build_test_scene(showbase) -> TestScene:
    """Build the M1 test scene under `showbase.render` and return its handles."""
    render = showbase.render
    showbase.setBackgroundColor(*SKY_COLOR)

    _build_lighting(render)
    ground = _build_ground(render)
    car = _build_car(render)
    lamp = _build_lamp(render)

    # With windowType="none" (self-test) there is no camera yet.
    if showbase.cam is not None:
        showbase.cam.reparentTo(render)
        showbase.cam.setPos(7.5, 8.5, 3.8)
        showbase.cam.lookAt(0.0, 0.0, 0.9)

    triangles = count_triangles(render)
    return TestScene(ground=ground, car=car, lamp=lamp, triangles=triangles)


def build_hud(showbase) -> OnscreenText:
    """Show the stage line and return the FPS text node for updates."""
    font_args = {"align": TextNode.ALeft, "shadow": (0, 0, 0, 0.6)}
    # a2dTopLeft places the origin at the top-left corner of the screen.
    OnscreenText(
        text=f"{APP_NAME} v{__version__} - {__stage__}",
        pos=(0.04, -0.05),
        scale=0.042,
        fg=(1.0, 0.80, 0.88, 1.0),
        parent=showbase.a2dTopLeft,
        **font_args,
    )
    OnscreenText(
        text="Test scene: flat ground, one GLB car, one lamp. Esc or close the window to quit.",
        pos=(0.04, -0.105),
        scale=0.034,
        fg=(0.90, 0.94, 1.0, 1.0),
        parent=showbase.a2dTopLeft,
        **font_args,
    )
    return OnscreenText(
        text="FPS: --",
        pos=(0.04, -0.175),
        scale=0.055,
        fg=(0.75, 1.0, 0.80, 1.0),
        parent=showbase.a2dTopLeft,
        **font_args,
    )
