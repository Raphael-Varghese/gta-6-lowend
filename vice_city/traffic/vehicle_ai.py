"""Simple lane-following traffic cars. They move along the road graph and use no physics.

A `TrafficCar` holds its current straight lane leg (`node`, `direction`, `s`)
or a junction curve (`curve`, `curve_s`). It follows the lane at a fixed
speed and picks straight, right, or left at every junction.
"""

from __future__ import annotations

import math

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
DEFAULT_WHEEL_RADIUS = 0.32  # metres, used when a car mesh has no wheel_radius tag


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
        # Wheel axles (front and rear) spin with the distance driven.
        self.wheel_radius = (
            float(np.getPythonTag("wheel_radius"))
            if np.hasPythonTag("wheel_radius")
            else DEFAULT_WHEEL_RADIUS
        )
        self.axles = [
            axle
            for axle in (np.find("**/axle_front"), np.find("**/axle_rear"))
            if not axle.isEmpty()
        ]
        self.wheel_spin = 0.0
        self._apply_spin()
        self._place_straight()

    def _apply_spin(self) -> None:
        for axle in self.axles:
            axle.setP(self.wheel_spin)

    def _spin_wheels(self, distance: float) -> None:
        """Roll the wheels for a driven distance in metres (forward = negative pitch)."""
        if not self.axles or self.wheel_radius <= 0.0 or distance == 0.0:
            return
        self.wheel_spin = (self.wheel_spin - math.degrees(distance / self.wheel_radius)) % 360.0
        self._apply_spin()

    def advance(self, dt: float) -> None:
        """Move the car along its lane at its current speed and roll its wheels."""
        if dt <= 0.0:
            return
        distance = self.speed * dt
        self._spin_wheels(distance)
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
