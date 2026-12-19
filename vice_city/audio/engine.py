"""Engine sound: a looping engine tone whose pitch and volume follow the car.

The engine loop is recorded at a playback rate of 1.0. The playback rate rises
from idle to full speed, and the gain rises with throttle and speed. The
engine is an effect, so its gain is master volume times effects volume times
the engine level.
"""

from __future__ import annotations

import math

ENGINE_IDLE_RATE = 0.80
ENGINE_MAX_RATE = 2.60
ENGINE_IDLE_LEVEL = 0.35
ENGINE_RATE_SMOOTHING = 6.0  # how fast the pitch follows a change, per second
ENGINE_LEVEL_SMOOTHING = 8.0  # how fast the volume follows a change, per second


def engine_target(speed_fraction: float, throttle: float) -> tuple[float, float]:
    """Return the target (play rate, level 0..1) for speed 0..1 and throttle 0..1."""
    speed = max(0.0, min(1.0, float(speed_fraction)))
    throttle = max(0.0, min(1.0, float(throttle)))
    rate = ENGINE_IDLE_RATE + (ENGINE_MAX_RATE - ENGINE_IDLE_RATE) * (
        0.65 * speed + 0.35 * throttle
    )
    load = max(throttle, 0.7 * speed)
    level = ENGINE_IDLE_LEVEL + (1.0 - ENGINE_IDLE_LEVEL) * load
    return (rate, level)


def _approach(current: float, target: float, smoothing: float, dt: float) -> float:
    if dt <= 0.0:
        return target
    factor = 1.0 - math.exp(-smoothing * dt)
    return current + (target - current) * factor


class EngineSound:
    """Drive one looping engine sound handle with playback rate and gain."""

    def __init__(self, sound=None) -> None:
        self._sound = sound
        self.playing = False
        self.rate = ENGINE_IDLE_RATE
        self.level = 0.0

    @property
    def loaded(self) -> bool:
        return self._sound is not None

    def start(self, gain: float) -> None:
        """Start the idle loop once at the given effect gain."""
        if self._sound is None or self.playing:
            return
        self.rate, self.level = engine_target(0.0, 0.0)
        self._sound.setLoop(True)
        self._sound.setPlayRate(round(self.rate, 4))
        self._sound.setVolume(round(max(0.0, gain) * self.level, 4))
        self._sound.play()
        self.playing = True

    def stop(self) -> None:
        """Stop the loop and drop the level to zero."""
        if self._sound is None or not self.playing:
            return
        self._sound.stop()
        self.playing = False
        self.level = 0.0

    def update(
        self, speed_fraction: float, throttle: float, dt: float, gain: float
    ) -> tuple[float, float]:
        """Move pitch and level toward the targets, then set the sound handle."""
        target_rate, target_level = engine_target(speed_fraction, throttle)
        self.rate = _approach(self.rate, target_rate, ENGINE_RATE_SMOOTHING, dt)
        self.level = _approach(self.level, target_level, ENGINE_LEVEL_SMOOTHING, dt)
        self.rate = min(ENGINE_MAX_RATE, max(ENGINE_IDLE_RATE, self.rate))
        self.level = min(1.0, max(0.0, self.level))
        if self._sound is not None:
            self._sound.setPlayRate(round(self.rate, 4))
        self.apply_gain(gain)
        return (self.rate, self.level)

    def apply_gain(self, gain: float) -> None:
        """Set the handle volume from the current level and the effect gain."""
        if self._sound is not None:
            self._sound.setVolume(round(max(0.0, gain) * self.level, 4))
