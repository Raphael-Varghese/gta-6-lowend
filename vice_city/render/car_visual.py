"""Player car animation: wheel spin, front-wheel steering, and body pitch and roll.

The car GLB has four wheel nodes at the hub centers and one body node. This
class turns the wheels with the car speed, steers the front wheels with the
real steering angle, and rocks the body shell for acceleration and cornering.
It looks for nodes by name and does nothing when a model has no such nodes.
"""

from __future__ import annotations

import math

from panda3d.core import NodePath

WHEEL_NAMES = ("Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR")
FRONT_WHEELS = ("Wheel_FL", "Wheel_FR")
BODY_PIVOT_Z = 0.45  # metres above the ground; body shell rocks around this point
MAX_PITCH_DEG = 2.6
MAX_ROLL_DEG = 4.5
PITCH_PER_ACCEL = 0.16  # degrees per m/s²
ROLL_PER_STEER_DEG = 0.16  # degrees of roll per degree of steering at full speed
PITCH_RATE = 6.0  # smoothing per second
ROLL_RATE = 6.0
STEER_RATE = 12.0
FULL_SPEED_FOR_ROLL = 30.0  # m/s; body roll reaches its full angle at this speed
HALF_PI = math.pi / 2.0


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class CarVisual:
    """Animates the player car model: spin, steer, and body tilt."""

    def __init__(self, car_model: NodePath, wheel_radius: float = 0.36) -> None:
        self.car_model = car_model
        self.wheel_radius = max(0.05, float(wheel_radius))
        self.wheels: dict[str, NodePath] = {}
        for name in WHEEL_NAMES:
            wheel = car_model.find(f"**/{name}")
            if not wheel.isEmpty():
                self.wheels[name] = wheel
        self.body_pivot: NodePath | None = None
        self.body: NodePath | None = None
        body = car_model.find("**/Body")
        if not body.isEmpty():
            pivot = car_model.attachNewNode("body_pivot")
            pivot.setPos(0.0, 0.0, BODY_PIVOT_Z)
            body.reparentTo(pivot)
            body.setPos(0.0, 0.0, -BODY_PIVOT_Z)
            self.body_pivot = pivot
            self.body = body
        self.spin_deg = 0.0
        self.steering_deg = 0.0
        self.pitch_deg = 0.0
        self.roll_deg = 0.0
        self._prev_speed: float | None = None
        self._apply()

    def reset(self) -> None:
        """Return every animated part to its rest pose (after a car reset)."""
        self.spin_deg = 0.0
        self.steering_deg = 0.0
        self.pitch_deg = 0.0
        self.roll_deg = 0.0
        self._prev_speed = None
        self._apply()

    def update(self, dt: float, speed_ms: float, steer_rad: float) -> None:
        """Advance wheel spin and smooth body pitch/roll for one frame.

        `steer_rad` is positive for a right turn (the same sign as steering input).
        """
        dt = _clamp(float(dt), 0.0, 0.1)
        speed = float(speed_ms)
        steer = _clamp(float(steer_rad), -HALF_PI, HALF_PI)

        target_steer = -math.degrees(steer)  # right turn = negative heading for the wheels
        blend = min(1.0, STEER_RATE * dt)
        self.steering_deg += (target_steer - self.steering_deg) * blend

        if dt > 0.0:
            # Rolling forward turns the wheel top toward the front (+Y): negative pitch.
            self.spin_deg = (self.spin_deg - math.degrees(speed * dt / self.wheel_radius)) % 360.0
            accel = 0.0 if self._prev_speed is None else (speed - self._prev_speed) / dt
            self._prev_speed = speed
            target_pitch = _clamp(accel * PITCH_PER_ACCEL, -MAX_PITCH_DEG, MAX_PITCH_DEG)
            speed_factor = _clamp(abs(speed) / FULL_SPEED_FOR_ROLL, 0.0, 1.0)
            target_roll = _clamp(
                -math.degrees(steer) * ROLL_PER_STEER_DEG * speed_factor * speed_factor,
                -MAX_ROLL_DEG,
                MAX_ROLL_DEG,
            )
            self.pitch_deg += (target_pitch - self.pitch_deg) * min(1.0, PITCH_RATE * dt)
            self.roll_deg += (target_roll - self.roll_deg) * min(1.0, ROLL_RATE * dt)
        self._apply()

    def _apply(self) -> None:
        for name, wheel in self.wheels.items():
            heading = self.steering_deg if name in FRONT_WHEELS else 0.0
            wheel.setHpr(heading, self.spin_deg, 0.0)
        if self.body_pivot is not None:
            self.body_pivot.setHpr(0.0, self.pitch_deg, self.roll_deg)
