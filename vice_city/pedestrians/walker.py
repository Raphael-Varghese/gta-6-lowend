"""Pedestrian movement along a sidewalk loop: walk, pause, and hurry.

- Each pedestrian walks at 0.9 to 1.5 m/s in one direction around its block.
- Now and then a pedestrian pauses for 1 to 3 seconds, then walks on.
- When the player car is close (within 12 m) and moving (over 2 m/s), a
  pedestrian hurries at 1.6 times its walk speed, and a pause ends at once.
- Pedestrians stay on their sidewalk loop. They have no physics body and do
  not collide with the car, other cars, or each other.

The visible figure is articulated (see `rig.py`): the walk cycle advances with
the distance walked, knees bend while each leg swings forward, arms swing
opposite the legs, and the torso bobs and leans. A pause blends into an idle
pose with slow breathing and a slow look left and right; a hurry switches to
a faster stride with a bigger swing and more forward lean.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from panda3d.core import NodePath

from .anim import EFFORT_HURRY, EFFORT_WALK, advance_phase, pedestrian_pose
from .rig import PedestrianRig
from .sidewalk import LOOP_LENGTH, SIDEWALK_HEIGHT, sidewalk_pose

WALK = "walk"
PAUSE = "pause"

PAUSE_CHANCE_PER_SECOND = 0.04
PAUSE_MIN_SECONDS = 1.0
PAUSE_MAX_SECONDS = 3.0
HURRY_RADIUS = 12.0  # metres from the car
HURRY_FACTOR = 1.6  # walk speed multiplier while the car is close
HURRY_MIN_CAR_SPEED = 2.0  # m/s; a parked or crawling car does not cause hurry
BLEND_RATE = 5.0  # pose blend per second between idle and walk
EFFORT_BLEND_RATE = 6.0  # effort blend per second between walk and hurry


@dataclass(eq=False)
class Pedestrian:
    """One walking person on a block's sidewalk loop."""

    np: NodePath
    block: tuple[int, int]
    s: float  # distance around the loop in metres
    direction: int  # +1 or -1
    walk_speed: float  # m/s
    rng: random.Random
    x: float = 0.0
    y: float = 0.0
    heading: float = 0.0
    state: str = WALK
    pause_left: float = 0.0
    hurry: bool = False
    phase: float = 0.0  # walk-cycle phase in radians
    idle_time: float = 0.0  # seconds spent since spawning (drives idle sway)
    blend: float = 1.0  # 0 = idle pose, 1 = walk pose
    effort: float = EFFORT_WALK  # 0.35 walk, 1.0 hurry
    rig: PedestrianRig | None = None

    def __post_init__(self) -> None:
        self.rig = PedestrianRig(self.np)
        self.phase = self.rng.uniform(0.0, 2.0 * math.pi)
        self.idle_time = 0.0
        self.blend = 1.0
        self.effort = EFFORT_WALK
        self.update_pose()

    def update_pose(self) -> None:
        """Move the scene node to the pose for the current `s` and apply the rig pose."""
        self.x, self.y, self.heading = sidewalk_pose(self.block, self.s, self.direction)
        self.np.setPos(self.x, self.y, SIDEWALK_HEIGHT)
        self.np.setH(self.heading)
        self._apply_pose()

    def _apply_pose(self) -> None:
        if self.rig is not None:
            self.rig.apply(pedestrian_pose(self.phase, self.effort, self.blend, self.idle_time))

    def advance(self, dt: float, focus, car_speed: float) -> None:
        """Advance walking, pausing, or hurrying by `dt` seconds, and pose the figure."""
        dt = max(0.0, float(dt))
        if dt <= 0.0:
            return
        dist = math.hypot(self.x - float(focus[0]), self.y - float(focus[1]))
        self.hurry = dist <= HURRY_RADIUS and abs(float(car_speed)) > HURRY_MIN_CAR_SPEED
        self.idle_time += dt

        if self.state == PAUSE:
            if self.hurry:
                # A close moving car makes a standing person walk on at once.
                self.state = WALK
                self.pause_left = 0.0
            else:
                self.pause_left -= dt
                if self.pause_left <= 0.0:
                    self.state = WALK
                    self.pause_left = 0.0
                # Settle into the idle pose while standing; do not move this step.
                self.blend = max(0.0, self.blend - BLEND_RATE * dt)
                self.effort += (EFFORT_WALK - self.effort) * min(1.0, EFFORT_BLEND_RATE * dt)
                self._apply_pose()
                return

        speed = self.walk_speed * (HURRY_FACTOR if self.hurry else 1.0)
        self.s = (self.s + self.direction * speed * dt) % LOOP_LENGTH
        target_effort = EFFORT_HURRY if self.hurry else EFFORT_WALK
        self.effort += (target_effort - self.effort) * min(1.0, EFFORT_BLEND_RATE * dt)
        self.phase = advance_phase(self.phase, speed, self.effort, dt)
        self.blend = min(1.0, self.blend + BLEND_RATE * dt)
        if not self.hurry and self.rng.random() < PAUSE_CHANCE_PER_SECOND * dt:
            self.state = PAUSE
            self.pause_left = self.rng.uniform(PAUSE_MIN_SECONDS, PAUSE_MAX_SECONDS)
        self.update_pose()
