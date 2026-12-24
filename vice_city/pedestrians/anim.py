"""Procedural pedestrian animation curves: walk cycles, hurry strides, and idle sway.

Pure math, no scene graph, so the pose curves can be checked on their own.
Angles are in degrees; `torso_z` is a small up/down offset in metres.

Walk cycle (phase in radians, one full cycle = two steps):
- Thighs swing with sin(phase); the other leg is half a cycle behind.
- Each knee bends while its leg swings forward, and is nearly straight at
  heel strike and through the stance phase.
- Arms swing opposite to the same-side leg, with a bent elbow that opens
  a little at the front of the swing.
- The torso leans forward, twists and rolls with the stride, and bobs down
  at double support.
Idle pose: nearly straight legs, relaxed arms, slow breathing bob, and a
slow look left and right with the torso.
"""

from __future__ import annotations

import math

TAU = 2.0 * math.pi

# Effort: 0 = slow amble, ~0.35 = normal walk, 1 = hurry.
EFFORT_WALK = 0.35
EFFORT_HURRY = 1.0

STRIDE_WALK_M = 1.42  # metres per full walk cycle at normal effort
STRIDE_HURRY_M = 1.00  # shorter, faster steps while hurrying

POSE_KEYS = (
    "thigh_l",
    "thigh_r",
    "shin_l",
    "shin_r",
    "arm_l",
    "arm_r",
    "fore_l",
    "fore_r",
    "torso_pitch",
    "torso_roll",
    "torso_yaw",
    "torso_z",
)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def stride_length(effort: float) -> float:
    """Metres covered by one full gait cycle (two steps) at a given effort."""
    return _lerp(STRIDE_WALK_M, STRIDE_HURRY_M, max(0.0, min(1.0, float(effort))))


def advance_phase(phase: float, speed: float, effort: float, dt: float) -> float:
    """Advance the walk-cycle phase for a moving person; returns the new phase."""
    speed = max(0.0, float(speed))
    dt = max(0.0, float(dt))
    if speed <= 0.0 or dt <= 0.0:
        return phase % TAU
    return (phase + TAU * speed * dt / stride_length(effort)) % TAU


def walk_pose(phase: float, effort: float) -> dict[str, float]:
    """Joint angles for a person mid-stride at `phase` with effort in 0..1."""
    effort = max(0.0, min(1.0, float(effort)))
    s = math.sin(phase)
    c = math.cos(phase)
    leg_swing = _lerp(23.0, 41.0, effort)
    knee_bend = _lerp(36.0, 62.0, effort)
    arm_swing = _lerp(17.0, 35.0, effort)
    elbow = _lerp(13.0, 32.0, effort)
    lean = _lerp(3.5, 11.0, effort)
    bob = _lerp(0.020, 0.040, effort)
    twist = _lerp(3.5, 8.0, effort)
    roll = _lerp(1.2, 2.6, effort)

    # Knee bends most at mid-swing of the same leg (cos(phase) > 0 for the left leg).
    knee_l = knee_bend * (max(0.0, c) ** 1.3)
    knee_r = knee_bend * (max(0.0, -c) ** 1.3)
    # Elbows open slightly as the arm swings forward.
    fore_l = elbow * (0.75 + 0.45 * max(0.0, -s))
    fore_r = elbow * (0.75 + 0.45 * max(0.0, s))
    return {
        "thigh_l": leg_swing * s,
        "thigh_r": -leg_swing * s,
        "shin_l": -knee_l,
        "shin_r": -knee_r,
        "arm_l": -arm_swing * s,
        "arm_r": arm_swing * s,
        "fore_l": fore_l,
        "fore_r": fore_r,
        "torso_pitch": -lean,
        "torso_roll": roll * s + 0.8 * effort * math.sin(phase * 2.0),
        "torso_yaw": -twist * s,
        "torso_z": bob * (abs(c) - 0.62),
    }


def idle_pose(idle_time: float) -> dict[str, float]:
    """Standing pose: relaxed limbs, slow breathing bob, and a slow look around."""
    t = float(idle_time)
    return {
        "thigh_l": 1.8,
        "thigh_r": -1.8,
        "shin_l": -2.0,
        "shin_r": -2.0,
        "arm_l": 2.5 + 1.0 * math.sin(t * 0.9),
        "arm_r": -2.0 - 1.0 * math.sin(t * 0.9 + 0.6),
        "fore_l": 8.0 + 2.5 * math.sin(t * 1.1),
        "fore_r": 7.0 + 2.5 * math.sin(t * 1.1 + 0.7),
        "torso_pitch": 1.2 * math.sin(t * 0.8),
        "torso_roll": 1.7 * math.sin(t * 0.55),
        "torso_yaw": 7.5 * math.sin(t * 0.33),
        "torso_z": 0.008 * math.sin(t * 1.7),
    }


def pedestrian_pose(phase: float, effort: float, moving: float, idle_time: float) -> dict[str, float]:
    """Blend between the idle pose and the walk pose (`moving` 0..1)."""
    moving = max(0.0, min(1.0, float(moving)))
    walk = walk_pose(phase, effort)
    if moving >= 1.0:
        return walk
    idle = idle_pose(idle_time)
    if moving <= 0.0:
        return idle
    return {key: _lerp(idle[key], walk[key], moving) for key in POSE_KEYS}
