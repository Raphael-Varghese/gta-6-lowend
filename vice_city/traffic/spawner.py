"""Traffic manager: build low-poly traffic cars, spawn them near the player, remove them far away.

- Cars spawn on right-hand lanes of roads in loaded chunks, at 55 to 130 m
  from the player, with at least 16 m between cars.
- Cars follow their lane, turn at junctions, and slow down behind another
  traffic car in the same lane. They use no Bullet bodies.
- Cars are removed when they are farther than 190 m from the player or when
  the road chunk under them is no longer loaded.
- The car count is capped at `max_cars` (12 by default).
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass

from panda3d.core import NodePath

from ..render.shapes import make_boxes
from .road_graph import (
    DIRECTIONS,
    STRAIGHT_LENGTH,
    lane_start,
    owner_chunk,
)
from .vehicle_ai import TrafficCar

MAX_TRAFFIC_CARS = 12
TRAFFIC_SEED = 20260719
TRAFFIC_SPAWN_INTERVAL = 0.5  # seconds between spawns while below the cap
TRAFFIC_SPAWN_MIN_DISTANCE = 55.0
TRAFFIC_SPAWN_MAX_DISTANCE = 130.0
TRAFFIC_DESPAWN_DISTANCE = 190.0
TRAFFIC_MIN_SPACING = 16.0
TRAFFIC_SPAWN_EDGE_MARGIN = 12.0  # keep spawns away from junction curves
TRAFFIC_MIN_SPEED = 10.0  # m/s (36 km/h)
TRAFFIC_MAX_SPEED = 15.0  # m/s (54 km/h)

# Car-following: slow down when another traffic car is close ahead in the lane.
FOLLOW_DISTANCE = 14.0
FOLLOW_MIN_GAP = 5.0
FOLLOW_GAIN = 1.6
SPEED_ACCEL = 4.0
SPEED_BRAKE = 12.0

TRAFFIC_COLORS = (
    (0.92, 0.92, 0.94, 1.0),  # white
    (0.25, 0.55, 0.88, 1.0),  # blue
    (0.98, 0.80, 0.25, 1.0),  # yellow
    (0.35, 0.72, 0.45, 1.0),  # green
    (0.95, 0.45, 0.20, 1.0),  # orange
    (0.65, 0.35, 0.80, 1.0),  # purple
    (0.80, 0.16, 0.20, 1.0),  # red
    (0.28, 0.78, 0.82, 1.0),  # teal
)
GLASS_COLOR = (0.12, 0.18, 0.26, 1.0)
TIRE_COLOR = (0.04, 0.04, 0.05, 1.0)
HEADLIGHT_COLOR = (1.0, 0.95, 0.72, 1.0)
TAILLIGHT_COLOR = (0.90, 0.10, 0.12, 1.0)


@dataclass
class TrafficStats:
    """Counters from the last traffic update."""

    cars: int = 0
    spawned: int = 0  # total since the system was created
    removed: int = 0  # total since the system was created


def build_traffic_car(name: str, body_color) -> NodePath:
    """Return one traffic car mesh in local space: +Y forward, wheels on z = 0."""
    boxes = [
        # Body, cabin, and a dark window band around the cabin.
        ((1.78, 4.0, 0.52), body_color, (0.0, 0.0, 0.60)),
        ((1.50, 1.85, 0.40), body_color, (0.0, -0.20, 1.06)),
        ((1.53, 1.88, 0.22), GLASS_COLOR, (0.0, -0.20, 1.09)),
        # Four wheels.
        ((0.22, 0.64, 0.62), TIRE_COLOR, (0.86, 1.25, 0.31)),
        ((0.22, 0.64, 0.62), TIRE_COLOR, (-0.86, 1.25, 0.31)),
        ((0.22, 0.64, 0.62), TIRE_COLOR, (0.86, -1.25, 0.31)),
        ((0.22, 0.64, 0.62), TIRE_COLOR, (-0.86, -1.25, 0.31)),
        # Headlights at the front (+Y) and taillights at the back (-Y).
        ((0.32, 0.06, 0.12), HEADLIGHT_COLOR, (0.55, 2.02, 0.68)),
        ((0.32, 0.06, 0.12), HEADLIGHT_COLOR, (-0.55, 2.02, 0.68)),
        ((0.34, 0.06, 0.12), TAILLIGHT_COLOR, (0.55, -2.02, 0.68)),
        ((0.34, 0.06, 0.12), TAILLIGHT_COLOR, (-0.55, -2.02, 0.68)),
    ]
    return make_boxes(name, boxes)


class TrafficSystem:
    """Spawn, move, and remove lane-following traffic cars around a focus point."""

    def __init__(
        self,
        parent: NodePath,
        *,
        max_cars: int = MAX_TRAFFIC_CARS,
        seed: int = TRAFFIC_SEED,
        spawn_interval: float = TRAFFIC_SPAWN_INTERVAL,
        spawn_min_distance: float = TRAFFIC_SPAWN_MIN_DISTANCE,
        spawn_max_distance: float = TRAFFIC_SPAWN_MAX_DISTANCE,
        despawn_distance: float = TRAFFIC_DESPAWN_DISTANCE,
        min_spacing: float = TRAFFIC_MIN_SPACING,
        min_speed: float = TRAFFIC_MIN_SPEED,
        max_speed: float = TRAFFIC_MAX_SPEED,
    ) -> None:
        self.root = parent.attachNewNode("traffic")
        self.max_cars = max_cars
        self.spawn_interval = spawn_interval
        self.spawn_min_distance = spawn_min_distance
        self.spawn_max_distance = spawn_max_distance
        self.despawn_distance = despawn_distance
        self.min_spacing = min_spacing
        self.min_speed = min_speed
        self.max_speed = max_speed

        self.cars: list[TrafficCar] = []
        self._rng = random.Random(seed)
        self._next_car_id = 0
        self._spawn_timer = 0.0
        self.spawned_total = 0
        self.removed_total = 0
        self._max_update_ms = 0.0
        self.stats = TrafficStats()

    # -- public interface --------------------------------------------------

    @property
    def max_update_ms(self) -> float:
        """Longest main-thread update time seen so far (milliseconds)."""
        return self._max_update_ms

    def preload(self, focus, loaded_chunks) -> TrafficStats:
        """Remove all cars and fill the ring around `focus` at once (start and reset)."""
        self.clear()
        loaded = set(loaded_chunks)
        for _ in range(self.max_cars):
            if not self._spawn_one(focus, loaded, attempts=120):
                break
        self._spawn_timer = self.spawn_interval
        self._publish_stats()
        return self.stats

    def update(self, dt: float, focus, loaded_chunks) -> TrafficStats:
        """Call once per frame with the player position and the loaded chunk set."""
        start = time.perf_counter()
        fx, fy = float(focus[0]), float(focus[1])
        loaded = set(loaded_chunks)

        self._update_speeds(dt)
        for car in self.cars:
            car.advance(max(0.0, dt))

        # Remove cars that are now far away or on a road chunk that is no longer loaded.
        kept: list[TrafficCar] = []
        for car in self.cars:
            if not loaded:
                remove = True
            elif math.hypot(car.x - fx, car.y - fy) > self.despawn_distance:
                remove = True
            else:
                remove = owner_chunk(car.direction, car.x, car.y) not in loaded
            if remove:
                car.np.removeNode()
                self.removed_total += 1
            else:
                kept.append(car)
        self.cars = kept

        # Spawn at most one car per spawn interval while below the cap.
        self._spawn_timer = max(0.0, self._spawn_timer - max(0.0, dt))
        if len(self.cars) < self.max_cars and self._spawn_timer <= 0.0:
            if self._spawn_one((fx, fy), loaded, attempts=48):
                self._spawn_timer = self.spawn_interval
            else:
                self._spawn_timer = 0.2  # try again soon

        self._publish_stats()
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        if elapsed_ms > self._max_update_ms:
            self._max_update_ms = elapsed_ms
        return self.stats

    def clear(self) -> None:
        """Remove every traffic car and its scene node."""
        for car in self.cars:
            car.np.removeNode()
        self.cars.clear()
        self._spawn_timer = 0.0
        self._publish_stats()

    def shutdown(self) -> None:
        """Remove all traffic cars and the traffic root node."""
        self.clear()
        self.root.removeNode()

    # -- internals ---------------------------------------------------------

    def _publish_stats(self) -> None:
        self.stats = TrafficStats(
            cars=len(self.cars),
            spawned=self.spawned_total,
            removed=self.removed_total,
        )

    def _update_speeds(self, dt: float) -> None:
        """Slow a traffic car when another traffic car is close ahead in its lane."""
        if dt <= 0.0:
            return
        cars = self.cars
        for car in cars:
            dx, dy = car.direction
            target = car.cruise_speed
            for other in cars:
                if other is car:
                    continue
                rx = other.x - car.x
                ry = other.y - car.y
                ahead = rx * dx + ry * dy
                if 0.0 < ahead < FOLLOW_DISTANCE:
                    lateral = abs(rx * dy - ry * dx)
                    if lateral < 1.8:
                        allowed = max(0.0, (ahead - FOLLOW_MIN_GAP) * FOLLOW_GAIN)
                        if allowed < target:
                            target = allowed
            if target >= car.speed:
                car.speed = min(target, car.speed + SPEED_ACCEL * dt)
            else:
                car.speed = max(target, car.speed - SPEED_BRAKE * dt)

    def _spawn_one(self, focus, loaded, attempts: int) -> bool:
        """Try to add one car on a loaded lane in the spawn ring around `focus`."""
        if not loaded or len(self.cars) >= self.max_cars:
            return False
        chunks = sorted(loaded)
        fx, fy = float(focus[0]), float(focus[1])
        for _ in range(attempts):
            ci, cj = self._rng.choice(chunks)
            direction = self._rng.choice(DIRECTIONS)
            # Straight lane leg that runs through this chunk's owned road.
            if direction[0] == 0:  # vertical road on the west edge of the chunk
                node = (ci, cj) if direction[1] > 0 else (ci, cj + 1)
            else:  # horizontal road on the south edge of the chunk
                node = (ci, cj) if direction[0] > 0 else (ci + 1, cj)
            s = self._rng.uniform(
                TRAFFIC_SPAWN_EDGE_MARGIN, STRAIGHT_LENGTH - TRAFFIC_SPAWN_EDGE_MARGIN
            )
            sx, sy = lane_start(node, direction)
            x = sx + direction[0] * s
            y = sy + direction[1] * s

            dist = math.hypot(x - fx, y - fy)
            if dist < self.spawn_min_distance or dist > self.spawn_max_distance:
                continue
            if any(math.hypot(car.x - x, car.y - y) < self.min_spacing for car in self.cars):
                continue

            color = TRAFFIC_COLORS[self._rng.randrange(len(TRAFFIC_COLORS))]
            name = f"traffic_car_{self._next_car_id}"
            self._next_car_id += 1
            np = build_traffic_car(name, color)
            np.reparentTo(self.root)
            cruise_speed = self._rng.uniform(self.min_speed, self.max_speed)
            car_rng = random.Random(self._rng.getrandbits(64))
            self.cars.append(TrafficCar(np, node, direction, s, cruise_speed, car_rng))
            self.spawned_total += 1
            return True
        return False
