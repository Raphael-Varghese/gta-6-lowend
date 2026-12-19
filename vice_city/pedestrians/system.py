"""Pedestrian manager: build low-poly people, spawn them on sidewalks near the player.

- People spawn on the sidewalk loops of loaded chunks, at 25 to 110 m from
  the player, with at least 1.6 m between people.
- Each person walks one direction around a block at 0.9 to 1.5 m/s, pauses
  now and then, and hurries when the player car is close and moving.
- A person is removed when it is farther than 150 m from the player or when
  its block's chunk is no longer loaded.
- The count is capped at `max_pedestrians` (16 by default).
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass

from panda3d.core import NodePath

from ..render.shapes import make_boxes
from .sidewalk import LOOP_LENGTH, sidewalk_pose
from .walker import Pedestrian

MAX_PEDESTRIANS = 16
PEDESTRIAN_SEED = 20260824
PEDESTRIAN_SPAWN_INTERVAL = 0.4  # seconds between spawns while below the cap
PEDESTRIAN_SPAWN_MIN_DISTANCE = 25.0
PEDESTRIAN_SPAWN_MAX_DISTANCE = 110.0
PEDESTRIAN_DESPAWN_DISTANCE = 150.0
PEDESTRIAN_MIN_SPACING = 1.6
PEDESTRIAN_MIN_SPEED = 0.9  # m/s
PEDESTRIAN_MAX_SPEED = 1.5  # m/s

SHIRT_COLORS = (
    (0.95, 0.42, 0.62, 1.0),  # pink
    (0.32, 0.68, 0.92, 1.0),  # blue
    (0.98, 0.86, 0.36, 1.0),  # yellow
    (0.92, 0.94, 0.96, 1.0),  # white
    (0.45, 0.80, 0.56, 1.0),  # green
    (0.95, 0.56, 0.28, 1.0),  # orange
    (0.68, 0.44, 0.86, 1.0),  # purple
    (0.26, 0.78, 0.80, 1.0),  # teal
)
PANTS_COLORS = (
    (0.16, 0.20, 0.32, 1.0),  # navy
    (0.24, 0.24, 0.26, 1.0),  # charcoal
    (0.36, 0.30, 0.24, 1.0),  # brown
    (0.72, 0.74, 0.78, 1.0),  # light grey
)
SKIN_COLORS = (
    (0.96, 0.80, 0.66, 1.0),
    (0.84, 0.64, 0.48, 1.0),
    (0.62, 0.44, 0.32, 1.0),
    (0.42, 0.29, 0.22, 1.0),
)
HAIR_COLORS = (
    (0.12, 0.10, 0.10, 1.0),
    (0.34, 0.22, 0.12, 1.0),
    (0.72, 0.58, 0.30, 1.0),
    (0.58, 0.20, 0.62, 1.0),  # pink hair
)
PEDESTRIAN_BOXES = 7  # two legs, torso, two arms, head, hair
PEDESTRIAN_TRIANGLES = PEDESTRIAN_BOXES * 12  # 84


@dataclass
class PedestrianStats:
    """Counters from the last pedestrian update."""

    pedestrians: int = 0
    walking: int = 0
    pausing: int = 0
    spawned: int = 0  # total since the system was created
    removed: int = 0  # total since the system was created


def build_pedestrian(name: str, shirt_color, pants_color, skin_color, hair_color) -> NodePath:
    """Return one low-poly person in local space: facing +Y, feet on z = 0."""
    boxes = [
        # Legs.
        ((0.17, 0.22, 0.80), pants_color, (-0.11, 0.0, 0.40)),
        ((0.17, 0.22, 0.80), pants_color, (0.11, 0.0, 0.40)),
        # Torso and arms.
        ((0.44, 0.26, 0.62), shirt_color, (0.0, 0.0, 1.11)),
        ((0.13, 0.18, 0.56), shirt_color, (-0.30, 0.0, 1.08)),
        ((0.13, 0.18, 0.56), shirt_color, (0.30, 0.0, 1.08)),
        # Head and hair.
        ((0.24, 0.24, 0.28), skin_color, (0.0, 0.0, 1.58)),
        ((0.27, 0.27, 0.10), hair_color, (0.0, 0.0, 1.75)),
    ]
    return make_boxes(name, boxes)


class PedestrianSystem:
    """Spawn, move, and remove sidewalk pedestrians around a focus point."""

    def __init__(
        self,
        parent: NodePath,
        *,
        max_pedestrians: int = MAX_PEDESTRIANS,
        seed: int = PEDESTRIAN_SEED,
        spawn_interval: float = PEDESTRIAN_SPAWN_INTERVAL,
        spawn_min_distance: float = PEDESTRIAN_SPAWN_MIN_DISTANCE,
        spawn_max_distance: float = PEDESTRIAN_SPAWN_MAX_DISTANCE,
        despawn_distance: float = PEDESTRIAN_DESPAWN_DISTANCE,
        min_spacing: float = PEDESTRIAN_MIN_SPACING,
        min_speed: float = PEDESTRIAN_MIN_SPEED,
        max_speed: float = PEDESTRIAN_MAX_SPEED,
    ) -> None:
        self.root = parent.attachNewNode("pedestrians")
        self.max_pedestrians = max_pedestrians
        self.spawn_interval = spawn_interval
        self.spawn_min_distance = spawn_min_distance
        self.spawn_max_distance = spawn_max_distance
        self.despawn_distance = despawn_distance
        self.min_spacing = min_spacing
        self.min_speed = min_speed
        self.max_speed = max_speed

        self.pedestrians: list[Pedestrian] = []
        self._rng = random.Random(seed)
        self._next_pedestrian_id = 0
        self._spawn_timer = 0.0
        self.spawned_total = 0
        self.removed_total = 0
        self._max_update_ms = 0.0
        self.stats = PedestrianStats()

    # -- public interface --------------------------------------------------

    @property
    def max_update_ms(self) -> float:
        """Longest main-thread update time seen so far (milliseconds)."""
        return self._max_update_ms

    def preload(self, focus, loaded_chunks) -> PedestrianStats:
        """Remove all people and fill the ring around `focus` at once (start and reset)."""
        self.clear()
        loaded = set(loaded_chunks)
        for _ in range(self.max_pedestrians):
            if not self._spawn_one(focus, loaded, attempts=160):
                break
        self._spawn_timer = self.spawn_interval
        self._publish_stats()
        return self.stats

    def update(self, dt: float, focus, loaded_chunks, car_speed: float = 0.0) -> PedestrianStats:
        """Call once per frame with the player position, loaded chunks, and car speed."""
        start = time.perf_counter()
        fx, fy = float(focus[0]), float(focus[1])
        loaded = set(loaded_chunks)

        for person in self.pedestrians:
            person.advance(dt, (fx, fy), car_speed)

        # Remove people that are far away or on a block that is no longer loaded.
        kept: list[Pedestrian] = []
        for person in self.pedestrians:
            if not loaded:
                remove = True
            elif math.hypot(person.x - fx, person.y - fy) > self.despawn_distance:
                remove = True
            else:
                remove = person.block not in loaded
            if remove:
                person.np.removeNode()
                self.removed_total += 1
            else:
                kept.append(person)
        self.pedestrians = kept

        # Spawn at most one person per spawn interval while below the cap.
        self._spawn_timer = max(0.0, self._spawn_timer - max(0.0, float(dt)))
        if len(self.pedestrians) < self.max_pedestrians and self._spawn_timer <= 0.0:
            if self._spawn_one((fx, fy), loaded, attempts=64):
                self._spawn_timer = self.spawn_interval
            else:
                self._spawn_timer = 0.2  # try again soon

        self._publish_stats()
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        if elapsed_ms > self._max_update_ms:
            self._max_update_ms = elapsed_ms
        return self.stats

    def clear(self) -> None:
        """Remove every pedestrian and its scene node."""
        for person in self.pedestrians:
            person.np.removeNode()
        self.pedestrians.clear()
        self._spawn_timer = 0.0
        self._publish_stats()

    def shutdown(self) -> None:
        """Remove all pedestrians and the pedestrian root node."""
        self.clear()
        self.root.removeNode()

    # -- internals ---------------------------------------------------------

    def _publish_stats(self) -> None:
        pausing = sum(1 for person in self.pedestrians if person.state == "pause")
        self.stats = PedestrianStats(
            pedestrians=len(self.pedestrians),
            walking=len(self.pedestrians) - pausing,
            pausing=pausing,
            spawned=self.spawned_total,
            removed=self.removed_total,
        )

    def _spawn_one(self, focus, loaded, attempts: int) -> bool:
        """Try to add one person on a loaded block's sidewalk in the spawn ring."""
        if not loaded or len(self.pedestrians) >= self.max_pedestrians:
            return False
        blocks = sorted(loaded)
        fx, fy = float(focus[0]), float(focus[1])
        for _ in range(attempts):
            block = self._rng.choice(blocks)
            s = self._rng.uniform(0.0, LOOP_LENGTH)
            direction = self._rng.choice((-1, 1))
            x, y, _heading = sidewalk_pose(block, s, direction)

            dist = math.hypot(x - fx, y - fy)
            if dist < self.spawn_min_distance or dist > self.spawn_max_distance:
                continue
            if any(
                math.hypot(person.x - x, person.y - y) < self.min_spacing
                for person in self.pedestrians
            ):
                continue

            shirt = SHIRT_COLORS[self._rng.randrange(len(SHIRT_COLORS))]
            pants = PANTS_COLORS[self._rng.randrange(len(PANTS_COLORS))]
            skin = SKIN_COLORS[self._rng.randrange(len(SKIN_COLORS))]
            hair = HAIR_COLORS[self._rng.randrange(len(HAIR_COLORS))]
            name = f"pedestrian_{self._next_pedestrian_id}"
            self._next_pedestrian_id += 1
            np = build_pedestrian(name, shirt, pants, skin, hair)
            np.reparentTo(self.root)
            walk_speed = self._rng.uniform(self.min_speed, self.max_speed)
            person_rng = random.Random(self._rng.getrandbits(64))
            self.pedestrians.append(
                Pedestrian(np, block, s, direction, walk_speed, person_rng)
            )
            self.spawned_total += 1
            return True
        return False
