"""Third-person chase camera. It reads the car transform and does not drive it."""

from __future__ import annotations

import math

from panda3d.core import NodePath, Vec3


class FollowCamera:
    """Smooth camera behind the car, looking at it from above."""

    def __init__(
        self,
        cam: NodePath,
        target: NodePath,
        distance: float = 7.8,
        height: float = 3.2,
        look_height: float = 1.0,
        stiffness: float = 6.0,
    ) -> None:
        self.cam = cam
        self.target = target
        self.distance = distance
        self.height = height
        self.look_height = look_height
        self.stiffness = stiffness
        self._position: Vec3 | None = None

    def _desired_position(self) -> Vec3:
        ref = self.cam.getParent()
        target_pos = self.target.getPos(ref)
        forward = self.target.getQuat(ref).getForward()
        flat = Vec3(forward.x, forward.y, 0.0)
        if flat.lengthSquared() < 1e-8:
            flat = Vec3(0.0, 1.0, 0.0)
        flat.normalize()
        return target_pos - flat * self.distance + Vec3(0.0, 0.0, self.height)

    def _look_at_target(self) -> None:
        ref = self.cam.getParent()
        target_pos = self.target.getPos(ref)
        self.cam.lookAt(target_pos + Vec3(0.0, 0.0, self.look_height))

    def snap(self) -> None:
        """Jump to the follow position at once (start, reset)."""
        self._position = self._desired_position()
        self.cam.setPos(self._position)
        self._look_at_target()

    def update(self, dt: float) -> None:
        """Move toward the follow position with smoothing."""
        desired = self._desired_position()
        if self._position is None:
            self._position = desired
        else:
            alpha = 1.0 - math.exp(-self.stiffness * max(0.0, min(dt, 0.1)))
            self._position = self._position + (desired - self._position) * alpha
        self.cam.setPos(self._position)
        self._look_at_target()
