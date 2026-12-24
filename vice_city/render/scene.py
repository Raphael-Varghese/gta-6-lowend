"""Scene base: sunset sky dome, flat ground, the player car GLB, and classic lights.

The city itself comes from `vice_city.world.streaming.StreamingWorld`.
The sky dome is a plain vertex-coloured mesh with shaders, fog, and lights
switched off on it, so it stays the same in shader and classic renderer mode.
"""

from __future__ import annotations

from dataclasses import dataclass

import gltf
from panda3d.core import AmbientLight, DirectionalLight, GeomNode, GeomTriangles, GeomTristrips, GeomTrifans, NodePath

from ..paths import asset_path
from .lighting import (
    CLASSIC_AMBIENT_COLOR,
    CLASSIC_SUN_COLOR,
    FOG_COLOR,
    SUN_DIRECTION,
)
from .shapes import make_boxes
from .sky import build_sky

SKY_COLOR = FOG_COLOR  # window background behind the dome is the horizon colour
GROUND_HALF_SIZE = 4000.0
GROUND_COLOR = (0.27, 0.30, 0.36, 1.0)
CAR_MODEL = ("models", "car.glb")


@dataclass
class TestScene:
    """Handles to the nodes of the base scene and its geometry counts."""

    ground: NodePath
    car_model: NodePath
    sky: NodePath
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
    """Fixed-function lights for classic mode (the GLSL shader uses the same palette)."""
    ambient = AmbientLight("ambient")
    ambient.setColor((*CLASSIC_AMBIENT_COLOR, 1.0))
    render.setLight(render.attachNewNode(ambient))

    sun = DirectionalLight("sun")
    sun.setColor((*CLASSIC_SUN_COLOR, 1.0))
    # A directional light shines along its direction vector, so it travels away from the sun.
    sun.setDirection(-SUN_DIRECTION)
    sun_np = render.attachNewNode(sun)
    sun_np.setName("sun")
    render.setLight(sun_np)


def _build_ground(render: NodePath) -> NodePath:
    """One huge box with its top face 2 cm below the road, so the road never z-fights."""
    ground = make_boxes(
        "ground",
        [((2.0 * GROUND_HALF_SIZE, 2.0 * GROUND_HALF_SIZE, 0.04), GROUND_COLOR, (0.0, 0.0, -0.04))],
    )
    ground.reparentTo(render)
    return ground


def _build_car_model(render: NodePath) -> NodePath:
    model = gltf.load_model(str(asset_path(*CAR_MODEL)))
    car = NodePath(model)
    car.reparentTo(render)
    car.setName("car_model")
    return car


def build_test_scene(showbase) -> TestScene:
    """Build the base scene under `showbase.render` and return its handles.

    The car model is returned so the vehicle can parent it to the physics chassis.
    """
    render = showbase.render
    showbase.setBackgroundColor(*SKY_COLOR)

    _build_lighting(render)
    ground = _build_ground(render)
    sky = build_sky(render)
    car_model = _build_car_model(render)

    triangles = count_triangles(render)
    return TestScene(ground=ground, car_model=car_model, sky=sky, triangles=triangles)
