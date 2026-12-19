"""World mission marker: a dotted road ring and a floating spinning beacon.

Built once with two color sets (yellow for pickup, pink for dropoff) and shown
or hidden as needed, so no nodes are added while driving.
"""

from __future__ import annotations

import math

from .shapes import make_boxes

RING_RADIUS = 11.5  # metres; slightly inside the 12 m mission target radius
RING_SEGMENTS = 24
RING_Z = 0.25
BEACON_BASE_Z = 3.2  # metres above the road
BEACON_BOB = 0.4
BEACON_BOB_SPEED = 2.5
BEACON_SPIN_DEG_PER_S = 90.0
WHITE = (1.0, 1.0, 1.0, 1.0)
PICKUP_COLOR = (1.0, 0.86, 0.25, 1.0)
DROPOFF_COLOR = (1.0, 0.35, 0.68, 1.0)
KINDS = ("pickup", "dropoff")


def _ring_boxes():
    boxes = []
    for k in range(RING_SEGMENTS):
        angle = 2.0 * math.pi * k / RING_SEGMENTS
        boxes.append(
            (
                (1.0, 1.0, 0.14),
                WHITE,
                (RING_RADIUS * math.cos(angle), RING_RADIUS * math.sin(angle), RING_Z),
            )
        )
    return boxes


def _beacon_boxes():
    return [
        ((0.36, 0.36, 2.0), WHITE, (0.0, 0.0, 0.0)),
        ((1.7, 0.36, 0.36), WHITE, (0.0, 0.0, 0.0)),
        ((0.36, 1.7, 0.36), WHITE, (0.0, 0.0, 0.0)),
    ]


class MissionMarker:
    """Shows the active delivery target in the 3D world."""

    def __init__(self, showbase) -> None:
        self.root = showbase.render.attachNewNode("mission_marker")
        self.enabled = True
        self.active = False
        self.kind: str | None = None
        self.x = 0.0
        self.y = 0.0
        self.time = 0.0
        self._kind_nodes = {}
        self.rings = {}
        self.beacons = {}
        for kind, color in (("pickup", PICKUP_COLOR), ("dropoff", DROPOFF_COLOR)):
            kind_np = self.root.attachNewNode(f"mission_marker_{kind}")
            ring = make_boxes(
                "mission_ring",
                [(size, color, center) for size, _white, center in _ring_boxes()],
            )
            ring.reparentTo(kind_np)
            beacon = make_boxes(
                "mission_beacon",
                [(size, color, center) for size, _white, center in _beacon_boxes()],
            )
            beacon.reparentTo(kind_np)
            beacon.setZ(BEACON_BASE_Z)
            kind_np.hide()
            self._kind_nodes[kind] = kind_np
            self.rings[kind] = ring
            self.beacons[kind] = beacon
        self.root.hide()

    def _apply_visibility(self) -> None:
        if self.active and self.enabled:
            self.root.show()
        else:
            self.root.hide()

    def show_target(self, x: float, y: float, kind: str) -> None:
        """Place the marker at (x, y) and show the ring for `kind`."""
        if kind not in KINDS:
            raise ValueError(f"Unknown mission marker kind: {kind}")
        self.x = float(x)
        self.y = float(y)
        self.kind = kind
        self.active = True
        for name, node in self._kind_nodes.items():
            if name == kind:
                node.show()
            else:
                node.hide()
        self.root.setPos(self.x, self.y, 0.0)
        self._apply_visibility()

    def clear(self) -> None:
        """Hide the marker and forget the target."""
        self.active = False
        self.kind = None
        self.root.hide()

    def set_enabled(self, enabled: bool) -> None:
        """Hide the marker behind menus without losing the target."""
        self.enabled = bool(enabled)
        self._apply_visibility()

    def update(self, dt: float) -> None:
        """Spin and bob the beacon while the marker is shown."""
        if self.root.isHidden() or self.kind is None:
            return
        dt = max(0.0, float(dt))
        self.time += dt
        beacon = self.beacons[self.kind]
        beacon.setZ(BEACON_BASE_Z + BEACON_BOB * math.sin(self.time * BEACON_BOB_SPEED))
        beacon.setH((beacon.getH() + BEACON_SPIN_DEG_PER_S * dt) % 360.0)

    def destroy(self) -> None:
        root = getattr(self, "root", None)
        if root is not None:
            root.removeNode()
            self.root = None
