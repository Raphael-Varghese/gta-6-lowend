"""Handling numbers for the raycast car in one place.

Units: metres, kilograms, seconds, radians, newtons. Tuned on the test ground
with the headless simulation in `--self-test`.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VehicleTuning:
    # Chassis box and spawn.
    mass: float = 1150.0
    half_extents: tuple[float, float, float] = (0.85, 2.05, 0.50)
    spawn_height: float = 0.82  # chassis centre above the ground
    spawn_position: tuple[float, float] = (0.0, -20.0)
    # Chassis centre height when the car rests on its wheels. The visual model
    # origin is at the ground, so it is attached at this offset below the chassis.
    rest_height: float = 0.82

    # Wheels. Connection points are in chassis space; y is forward.
    wheel_radius: float = 0.36
    wheel_x: float = 0.84
    wheel_y: float = 1.38
    # Bullet keeps a fixed suspension rest length of 0.40 m (no setter in
    # Python). With the connection point 0.14 m below the chassis centre, the
    # car rests at 0.36 (radius) + 0.40 (rest) + 0.14 = 0.90 m. That matches
    # the visual model, whose origin is at the ground.
    connection_z: float = -0.14
    suspension_stiffness: float = 30.0
    suspension_compression: float = 0.6
    suspension_relaxation: float = 0.9
    max_suspension_travel_cm: float = 20.0
    roll_influence: float = 0.1
    front_friction_slip: float = 2.4
    rear_friction_slip: float = 2.4
    handbrake_friction_slip: float = 1.1  # rear grip while the handbrake is on

    # Engine and brakes. Rear-wheel drive: force is per rear wheel.
    engine_force: float = 3000.0
    reverse_force: float = 1400.0
    brake_force: float = 85.0
    rolling_brake: float = 8.0
    handbrake_force: float = 70.0
    max_speed_ms: float = 46.0  # about 165 km/h
    reverse_max_speed_ms: float = 11.0
    reverse_speed_threshold_ms: float = 0.8

    # Steering.
    max_steer_angle: float = 0.55  # radians at low speed
    steer_rate: float = 3.0  # radians per second
    steer_falloff: float = 0.07  # less lock as speed rises
    steer_return_rate: float = 4.0  # radians per second toward centre

    # Physics step.
    fixed_step: float = 1.0 / 60.0
    max_steps_per_frame: int = 5
