"""Delivery run mission logic: pickup, dropoff, timer, cash, and best cash.

Pure Python, no Panda3D. A run starts with a pickup point on a road 50 to
120 m from the car. Drive into the pickup ring (12 m) and a dropoff point
appears 140 to 320 m away. Each leg has a time limit based on its distance.
Reach the dropoff before the timer runs out to earn cash and get a new
dropoff. The run ends when the timer reaches zero.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from ..traffic.road_graph import DIRECTIONS, ROAD_SPACING, STRAIGHT_LENGTH, lane_start

IDLE = "idle"
PICKUP = "pickup"
DROPOFF = "dropoff"

TARGET_RADIUS = 12.0  # metres: drive within this distance of the target
FIRST_MIN_DISTANCE = 50.0
FIRST_MAX_DISTANCE = 120.0
LEG_MIN_DISTANCE = 140.0
LEG_MAX_DISTANCE = 320.0
MIN_TIME_LIMIT = 25.0
MAX_TIME_LIMIT = 60.0
BASE_TIME_LIMIT = 18.0
TIME_PER_METRE = 1.0 / 9.0  # seconds of limit per metre of leg
BASE_REWARD = 50.0
REWARD_PER_METRE = 0.8
REWARD_PER_SECOND = 2.0

TARGET_ATTEMPTS = 200
LEG_ATTEMPTS = 400


def time_limit_for_distance(distance_m: float) -> float:
    """Return the time limit in seconds for a leg of `distance_m` metres."""
    limit = BASE_TIME_LIMIT + max(0.0, float(distance_m)) * TIME_PER_METRE
    return round(max(MIN_TIME_LIMIT, min(MAX_TIME_LIMIT, limit)), 2)


def reward_for_leg(distance_m: float, time_left: float) -> int:
    """Return the cash for a finished leg: base, distance, and time bonus."""
    value = (
        BASE_REWARD
        + max(0.0, float(distance_m)) * REWARD_PER_METRE
        + max(0.0, float(time_left)) * REWARD_PER_SECOND
    )
    return int(round(value))


def sample_road_target(
    rng: random.Random,
    focus,
    min_distance: float,
    max_distance: float,
    attempts: int = TARGET_ATTEMPTS,
):
    """Pick a random point on a road lane at a distance from `focus`, or None."""
    fx, fy = float(focus[0]), float(focus[1])
    cx = int(round(fx / ROAD_SPACING))
    cy = int(round(fy / ROAD_SPACING))
    for _ in range(attempts):
        node = (cx + rng.randint(-3, 3), cy + rng.randint(-3, 3))
        direction = rng.choice(DIRECTIONS)
        s = rng.uniform(0.0, STRAIGHT_LENGTH)
        sx, sy = lane_start(node, direction)
        x = sx + direction[0] * s
        y = sy + direction[1] * s
        dist = math.hypot(x - fx, y - fy)
        if min_distance <= dist <= max_distance:
            return (x, y)
    return None


@dataclass
class DeliveryRun:
    """State of one delivery run: current target, timer, cash, and scores."""

    x: float = 0.0
    y: float = 0.0
    state: str = IDLE
    time_left: float = 0.0
    time_limit: float = 0.0
    cash: int = 0
    best_cash: int = 0
    deliveries: int = 0
    leg_distance: float = 0.0
    last_reward: int = 0
    last_result: str = ""  # "", "picked_up", "delivered", "timeout", "cancelled"
    rng: random.Random | None = None

    @property
    def active(self) -> bool:
        return self.state in (PICKUP, DROPOFF)

    def start(self, focus, rng: random.Random) -> bool:
        """Start a new run from `focus`. Returns False when a run is active or no target."""
        if self.active:
            return False
        target = sample_road_target(rng, focus, FIRST_MIN_DISTANCE, FIRST_MAX_DISTANCE)
        if target is None:
            return False
        self.rng = rng
        self.state = PICKUP
        self.x, self.y = target
        self.leg_distance = math.hypot(target[0] - focus[0], target[1] - focus[1])
        self.time_limit = time_limit_for_distance(self.leg_distance)
        self.time_left = self.time_limit
        self.cash = 0
        self.deliveries = 0
        self.last_reward = 0
        self.last_result = ""
        return True

    def cancel(self) -> bool:
        """Stop an active run and keep the best cash."""
        if not self.active:
            return False
        self.state = IDLE
        self.time_left = 0.0
        self.last_result = "cancelled"
        return True

    def _set_target(self, position, rng: random.Random, min_distance: float, max_distance: float) -> bool:
        target = sample_road_target(
            rng, position, min_distance, max_distance, attempts=LEG_ATTEMPTS
        )
        if target is None:
            return False
        self.x, self.y = target
        self.leg_distance = math.hypot(target[0] - position[0], target[1] - position[1])
        self.time_limit = time_limit_for_distance(self.leg_distance)
        self.time_left = self.time_limit
        return True

    def update(self, dt: float, position, rng: random.Random | None = None) -> str | None:
        """Advance the timer and check the target.

        Returns "picked_up", "delivered", or "timeout" on an event, else None.
        """
        if not self.active:
            return None
        if rng is None:
            rng = self.rng if self.rng is not None else random.Random(0)
        dt = max(0.0, float(dt))
        self.time_left = max(0.0, self.time_left - dt)
        px, py = float(position[0]), float(position[1])
        reached = math.hypot(px - self.x, py - self.y) <= TARGET_RADIUS
        if reached:
            if self.state == PICKUP:
                self.state = DROPOFF
                if not self._set_target(position, rng, LEG_MIN_DISTANCE, LEG_MAX_DISTANCE):
                    self.state = IDLE
                    self.time_left = 0.0
                    self.last_result = "timeout"
                    return "timeout"
                self.last_result = "picked_up"
                return "picked_up"
            reward = reward_for_leg(self.leg_distance, self.time_left)
            self.cash += reward
            self.deliveries += 1
            self.last_reward = reward
            self.best_cash = max(self.best_cash, self.cash)
            self.last_result = "delivered"
            if not self._set_target(position, rng, LEG_MIN_DISTANCE, LEG_MAX_DISTANCE):
                self.state = IDLE
                self.time_left = 0.0
                return "timeout"
            return "delivered"
        if self.time_left <= 0.0:
            self.state = IDLE
            self.last_result = "timeout"
            return "timeout"
        return None
