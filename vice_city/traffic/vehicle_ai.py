"""Simple lane-following traffic cars. They move along the road graph and use no physics.

A `TrafficCar` holds its current straight lane leg (`node`, `direction`, `s`)
or a junction curve (`curve`, `curve_s`). It follows the lane at a fixed
speed and picks straight, right, or left at every junction.
"""

from __future__ import annotations

from panda3d.core import NodePath

from .road_graph import (
    STRAIGHT_LENGTH,
    Direction,
    Node,
    PathCurve,
    choose_next_direction,
    direction_heading,
    lane_start,
    make_transition,
)

TRAFFIC_Z = 0.02  # metres above the road surface, avoids z-fighting


class TrafficCar:
    """One lane-following car with a scene node and a small path state."""

    def __init__(
        self,
        np: NodePath,
        node: Node,
        direction: Direction,
        s: float,
        cruise_speed: float,
        rng,
    ) -> None:
        self.np = np
        self.node = node
        self.direction = direction
        self.s = s
        self.cruise_speed = cruise_speed
        self.speed = cruise_speed  # current speed, set by the traffic system
        self.rng = rng

        self.curve: PathCurve | None = None
        self.curve_s = 0.0
        self._curve_node: Node | None = None
        self._curve_outgoing: Direction | None = None

        self.x = 0.0
        self.y = 0.0
        self.heading = 0.0
        self._place_straight()

    def advance(self, dt: float) -> None:
        """Move the car along its lane at its current speed."""
        if dt <= 0.0:
            return
        distance = self.speed * dt
        if distance <= 0.0:
            if self.curve is not None:
                self._place_curve()
            else:
                self._place_straight()
            return

        if self.curve is not None:
            self.curve_s += distance
            if self.curve_s < self.curve.length:
                self._place_curve()
                return
            if self._curve_node is None or self._curve_outgoing is None:
                raise RuntimeError("Traffic curve is missing its exit state")
            distance = self.curve_s - self.curve.length
            self.node = self._curve_node
            self.direction = self._curve_outgoing
            self.curve = None
            self.curve_s = 0.0
            self._curve_node = None
            self._curve_outgoing = None
            self.s = distance
        else:
            self.s += distance

        while self.s >= STRAIGHT_LENGTH:
            overflow = self.s - STRAIGHT_LENGTH
            next_node = (self.node[0] + self.direction[0], self.node[1] + self.direction[1])
            next_direction = choose_next_direction(self.rng, self.direction)
            curve = make_transition(next_node, self.direction, next_direction)
            if overflow < curve.length:
                self.curve = curve
                self.curve_s = overflow
                self._curve_node = next_node
                self._curve_outgoing = next_direction
                self._place_curve()
                return
            overflow -= curve.length
            self.node = next_node
            self.direction = next_direction
            self.s = overflow

        self._place_straight()

    def _place_straight(self) -> None:
        sx, sy = lane_start(self.node, self.direction)
        dx, dy = self.direction
        self.x = sx + dx * self.s
        self.y = sy + dy * self.s
        self.heading = direction_heading(self.direction)
        self.np.setPosHpr(self.x, self.y, TRAFFIC_Z, self.heading, 0.0, 0.0)

    def _place_curve(self) -> None:
        if self.curve is None:
            return
        self.x, self.y, self.heading = self.curve.sample(self.curve_s)
        self.np.setPosHpr(self.x, self.y, TRAFFIC_Z, self.heading, 0.0, 0.0)
