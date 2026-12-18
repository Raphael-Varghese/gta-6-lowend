"""Vehicle inputs and the state read by the camera and HUD."""

from __future__ import annotations

from dataclasses import dataclass

from panda3d.core import Vec3


@dataclass
class CarInputs:
    """Driver controls. Each value is in the range -1..1 or 0..1."""

    throttle: float = 0.0  # 0..1
    brake: float = 0.0  # 0..1; brakes, then reverses when almost stopped
    steering: float = 0.0  # -1 left .. +1 right
    handbrake: bool = False


@dataclass
class CarState:
    """A snapshot of the car for the follow camera and the HUD."""

    position: Vec3
    forward: Vec3
    speed_ms: float  # signed along the car forward axis


def speed_kmh(speed_ms: float) -> float:
    """Return the speed in kilometres per hour."""
    return abs(speed_ms) * 3.6
