"""Bullet raycast car: chassis rigid body, four raycast wheels, and controls.

The public interface is small so Bullet can be replaced later:
`apply_inputs`, `step`, `get_state`, `reset`.
"""

from __future__ import annotations

from panda3d.bullet import (
    BulletBoxShape,
    BulletPlaneShape,
    BulletRigidBodyNode,
    BulletVehicle,
    BulletWheel,
    BulletWorld,
    ZUp,
)
from panda3d.core import NodePath, TransformState, Vec3

from .car import CarInputs, CarState
from .tuning import VehicleTuning


class BulletCar:
    """A rear-wheel-drive car on a flat Bullet ground plane."""

    def __init__(self, parent: NodePath, tuning: VehicleTuning | None = None) -> None:
        self.tuning = tuning or VehicleTuning()
        t = self.tuning
        self.world = BulletWorld()
        self.world.setGravity(Vec3(0.0, 0.0, -9.81))

        # Static ground plane at z = 0.
        ground = BulletRigidBodyNode("ground")
        ground.addShape(BulletPlaneShape(Vec3(0.0, 0.0, 1.0), 0.0))
        self.world.attachRigidBody(ground)

        # Chassis rigid body.
        chassis = BulletRigidBodyNode("car_chassis")
        chassis.setMass(t.mass)
        chassis.addShape(BulletBoxShape(Vec3(*t.half_extents)))
        chassis.setLinearDamping(0.0)
        chassis.setAngularDamping(0.15)
        chassis.setDeactivationEnabled(False)
        self.chassis_node = chassis
        self.chassis = parent.attachNewNode(chassis)
        self.world.attachRigidBody(chassis)

        # Raycast vehicle with four wheels: front-left, front-right,
        # rear-left, rear-right. The car faces +Y; +X is the right side.
        self.vehicle = BulletVehicle(self.world, chassis)
        self.vehicle.setCoordinateSystem(ZUp)
        self.wheels: list[tuple[BulletWheel, bool]] = []
        for x, y, is_front in (
            (-t.wheel_x, t.wheel_y, True),
            (t.wheel_x, t.wheel_y, True),
            (-t.wheel_x, -t.wheel_y, False),
            (t.wheel_x, -t.wheel_y, False),
        ):
            wheel = self.vehicle.createWheel()
            wheel.setChassisConnectionPointCs(Vec3(x, y, t.connection_z))
            wheel.setFrontWheel(is_front)
            wheel.setWheelDirectionCs(Vec3(0.0, 0.0, -1.0))
            wheel.setWheelAxleCs(Vec3(1.0, 0.0, 0.0))
            wheel.setWheelRadius(t.wheel_radius)
            wheel.setSuspensionStiffness(t.suspension_stiffness)
            wheel.setWheelsDampingCompression(t.suspension_compression)
            wheel.setWheelsDampingRelaxation(t.suspension_relaxation)
            wheel.setMaxSuspensionTravelCm(t.max_suspension_travel_cm)
            wheel.setRollInfluence(t.roll_influence)
            wheel.setFrictionSlip(t.front_friction_slip if is_front else t.rear_friction_slip)
            self.wheels.append((wheel, is_front))
        self.world.attachVehicle(self.vehicle)

        self._steer_angle = 0.0
        self.reset()

    # -- public interface -------------------------------------------------

    def reset(self) -> None:
        """Put the car back at the spawn point, at rest and level."""
        self.teleport(*self.tuning.spawn_position, 0.0)

    def teleport(self, x: float, y: float, heading_deg: float = 0.0) -> None:
        """Place the car at rest at a given point and heading (for reset and tests)."""
        t = self.tuning
        state = TransformState.makePosHpr(Vec3(x, y, t.spawn_height), Vec3(heading_deg, 0.0, 0.0))
        self.chassis_node.setTransform(state)
        self.chassis_node.setLinearVelocity(Vec3(0.0, 0.0, 0.0))
        self.chassis_node.setAngularVelocity(Vec3(0.0, 0.0, 0.0))
        self.chassis_node.clearForces()
        self.chassis.setPos(x, y, t.spawn_height)
        self.chassis.setHpr(heading_deg, 0.0, 0.0)
        self._steer_angle = 0.0
        if self.vehicle.getNumWheels() > 0:
            self.vehicle.resetSuspension()
        for index, (wheel, is_front) in enumerate(self.wheels):
            self.vehicle.setSteeringValue(0.0, index)
            wheel.setEngineForce(0.0)
            wheel.setBrake(0.0)
            wheel.setFrictionSlip(
                self.tuning.front_friction_slip if is_front else self.tuning.rear_friction_slip
            )

    @property
    def steer_angle(self) -> float:
        """Current steering angle in radians; positive means steering right."""
        return self._steer_angle

    def get_state(self) -> CarState:
        """Return the current position, forward direction, and signed speed."""
        forward = self.chassis.getQuat(self.chassis.getParent()).getForward()
        velocity = self.chassis_node.getLinearVelocity()
        return CarState(
            position=self.chassis.getPos(self.chassis.getParent()),
            forward=forward,
            speed_ms=velocity.dot(forward),
        )

    def apply_inputs(self, inputs: CarInputs, dt: float) -> None:
        """Set engine force, brakes, handbrake, and steering for the next steps."""
        t = self.tuning
        state = self.get_state()

        # Steering: smooth toward the target and reduce lock at speed.
        target = _clamp(inputs.steering, -1.0, 1.0) * t.max_steer_angle
        target /= 1.0 + abs(state.speed_ms) * t.steer_falloff
        delta = target - self._steer_angle
        rate = t.steer_rate if abs(target) > abs(self._steer_angle) else t.steer_return_rate
        max_change = rate * dt
        self._steer_angle += _clamp(delta, -max_change, max_change)

        throttle = _clamp(inputs.throttle, 0.0, 1.0)
        brake = _clamp(inputs.brake, 0.0, 1.0)
        speed = state.speed_ms
        engine_force = 0.0
        wheel_brake = t.rolling_brake

        if throttle > 0.0:
            # Fade the engine force as the car nears top speed.
            fade = _clamp(1.0 - speed / t.max_speed_ms, 0.0, 1.0)
            engine_force = throttle * t.engine_force * fade
            wheel_brake = 0.0
        if brake > 0.0:
            if speed > t.reverse_speed_threshold_ms:
                # Brake while rolling forward.
                wheel_brake = brake * t.brake_force
            else:
                # Almost stopped: brake input reverses.
                fade = _clamp(1.0 + speed / t.reverse_max_speed_ms, 0.0, 1.0)
                engine_force = -brake * t.reverse_force * fade
                wheel_brake = 0.0

        # Steering input is positive to the right, which is a negative Bullet
        # steering angle when the car faces +Y with Z up.
        steer_angle = -self._steer_angle
        for index, (wheel, is_front) in enumerate(self.wheels):
            if is_front:
                self.vehicle.setSteeringValue(steer_angle, index)
                wheel.setEngineForce(0.0)
                wheel.setBrake(wheel_brake)
                wheel.setFrictionSlip(t.front_friction_slip)
            else:
                self.vehicle.setSteeringValue(0.0, index)
                wheel.setEngineForce(engine_force)
                if inputs.handbrake:
                    wheel.setBrake(t.handbrake_force)
                    wheel.setFrictionSlip(t.handbrake_friction_slip)
                else:
                    wheel.setBrake(wheel_brake)
                    wheel.setFrictionSlip(t.rear_friction_slip)

    def step(self, dt: float) -> None:
        """Advance the physics world by one fixed step."""
        self.world.doPhysics(dt)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))
