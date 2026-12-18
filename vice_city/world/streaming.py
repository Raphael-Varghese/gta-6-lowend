"""Stream chunks around the car, with LOD levels, distance culling and a seeded city layout.

- A background thread builds chunk data (pure Python, no scene graph).
- The main thread attaches at most `max_attach_per_frame` chunks per frame.
- Chunks inside `load_radius` of the car's chunk are loaded (radius 1 = 3x3,
  radius 2 = 5x5). A wider `prefetch_radius` ring is built ahead of time so a
  chunk border crossing does not wait for the worker.
- Loaded chunks switch between a detailed near mesh and a simple far mesh at
  `lod_near_distance`, with hysteresis to avoid flicker.
- Loaded chunks beyond `view_distance` are hidden (distance culling).
- Chunks outside the load radius are removed from the scene graph and from the
  Bullet world.
"""

from __future__ import annotations

import math
import queue
import threading
import time
from dataclasses import dataclass

from panda3d.bullet import BulletBoxShape, BulletRigidBodyNode, BulletWorld
from panda3d.core import NodePath, Vec3

from ..render.shapes import make_boxes
from .chunk import build_chunk_data, chunk_center, chunk_for_point
from .city_generator import CITY_SEED

LOD_NEAR = "near"
LOD_FAR = "far"


@dataclass
class StreamingStats:
    """Counters for the HUD and tests, from the last update."""

    center_chunk: tuple[int, int] = (0, 0)
    loaded: int = 0
    near: int = 0
    far: int = 0
    hidden: int = 0
    attached_this_frame: int = 0
    pending: int = 0
    ready: int = 0  # prefetched chunks built and waiting to attach
    buildings: int = 0  # buildings in the loaded chunks (plazas not counted)


@dataclass
class BuiltChunk:
    """Visual meshes built by the worker thread, waiting to be attached."""

    coord: tuple[int, int]
    near_np: NodePath
    far_np: NodePath
    colliders: list[tuple[str, tuple[float, float, float], tuple[float, float, float]]]
    buildings: int = 0


@dataclass
class LoadedChunk:
    coord: tuple[int, int]
    node: NodePath
    near: NodePath
    far: NodePath
    colliders: list[NodePath]
    lod: str | None = None
    visible: bool = True
    buildings: int = 0


class StreamingWorld:
    """Load, unload, LOD, and cull city chunks around a moving focus point."""

    def __init__(
        self,
        parent: NodePath,
        world: BulletWorld,
        *,
        load_radius: int = 1,
        prefetch_radius: int = 2,
        lod_near_distance: float = 120.0,
        lod_hysteresis: float = 5.0,
        view_distance: float = 200.0,
        max_attach_per_frame: int = 4,
        seed: int = CITY_SEED,
    ) -> None:
        self.root = parent.attachNewNode("world_chunks")
        self.world = world
        self.seed = seed
        self.load_radius = load_radius
        self.prefetch_radius = max(prefetch_radius, load_radius)
        self.lod_near_distance = lod_near_distance
        self.lod_hysteresis = lod_hysteresis
        self.view_distance = view_distance
        self.max_attach_per_frame = max_attach_per_frame

        self._loaded: dict[tuple[int, int], LoadedChunk] = {}
        self._ready: dict[tuple[int, int], BuiltChunk] = {}
        self._pending: set[tuple[int, int]] = set()
        self._requests: queue.Queue = queue.Queue()
        self._results: queue.Queue = queue.Queue()
        self._closing = False
        self._worker = threading.Thread(target=self._worker_loop, name="chunk-loader", daemon=True)
        self._worker.start()

        self._max_update_ms = 0.0
        self.stats = StreamingStats()

    # -- background side ---------------------------------------------------

    def _worker_loop(self) -> None:
        while True:
            coord = self._requests.get()
            if coord is None:
                break
            try:
                data = build_chunk_data(coord[0], coord[1], self.seed)
                built = BuiltChunk(
                    coord=coord,
                    near_np=make_boxes("near", data.near_boxes),
                    far_np=make_boxes("far", data.far_boxes),
                    colliders=data.colliders,
                    buildings=data.buildings,
                )
            except Exception as exc:  # keep the worker alive; report on the main thread
                built = exc
            self._results.put((coord, built))

    # -- public interface --------------------------------------------------

    @property
    def max_update_ms(self) -> float:
        """Longest main-thread update time seen so far (milliseconds)."""
        return self._max_update_ms

    def loaded_coords(self) -> set[tuple[int, int]]:
        return set(self._loaded)

    def get_chunk(self, coord: tuple[int, int]) -> LoadedChunk | None:
        return self._loaded.get(coord)

    def collider_count(self) -> int:
        return sum(len(chunk.colliders) for chunk in self._loaded.values())

    def update(self, focus) -> StreamingStats:
        """Call once per frame with the car position (or any (x, y) focus point)."""
        start = time.perf_counter()
        fx, fy = float(focus[0]), float(focus[1])

        center = chunk_for_point(fx, fy)
        r = self.load_radius
        wanted = {
            (center[0] + dx, center[1] + dy)
            for dx in range(-r, r + 1)
            for dy in range(-r, r + 1)
        }
        pr = self.prefetch_radius
        prefetch = {
            (center[0] + dx, center[1] + dy)
            for dx in range(-pr, pr + 1)
            for dy in range(-pr, pr + 1)
        }

        # Collect finished background builds.
        while True:
            try:
                coord, built = self._results.get_nowait()
            except queue.Empty:
                break
            self._pending.discard(coord)
            if isinstance(built, Exception):
                raise RuntimeError(f"Chunk {coord} build failed: {built}")
            if coord not in self._loaded and coord in prefetch:
                self._ready[coord] = built

        # Request prefetch chunks that are not built, pending, or loaded.
        for coord in prefetch:
            if coord in self._loaded or coord in self._ready or coord in self._pending:
                continue
            self._pending.add(coord)
            self._requests.put(coord)

        # Drop ready data that left the prefetch area.
        for coord in [c for c in self._ready if c not in prefetch]:
            del self._ready[coord]

        # Unload chunks that left the load area.
        for coord in [c for c in self._loaded if c not in wanted]:
            self._unload(coord)

        # Attach missing wanted chunks, nearest first, within the frame budget.
        attached = 0
        missing = sorted(
            (c for c in wanted if c not in self._loaded),
            key=lambda c: _dist2(chunk_center(c), fx, fy),
        )
        for coord in missing:
            if attached >= self.max_attach_per_frame:
                break
            built = self._ready.pop(coord, None)
            if built is None:
                if coord != center:
                    continue
                # The chunk under the car must exist at once: build it inline
                # and ignore the pending background result for the same chunk.
                built = self._build_now(*coord)
                self._pending.discard(coord)
            self._attach(built, fx, fy)
            attached += 1

        # LOD switch and distance culling for every loaded chunk.
        stats = StreamingStats(center_chunk=center, attached_this_frame=attached)
        for chunk in self._loaded.values():
            self._update_visual(chunk, fx, fy)
            stats.loaded += 1
            stats.buildings += chunk.buildings
            if not chunk.visible:
                stats.hidden += 1
            elif chunk.lod == LOD_NEAR:
                stats.near += 1
            else:
                stats.far += 1
        stats.pending = len(self._pending)
        stats.ready = len(self._ready)
        self.stats = stats

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        if elapsed_ms > self._max_update_ms:
            self._max_update_ms = elapsed_ms
        return stats

    def preload(self, focus, timeout: float = 3.0) -> StreamingStats:
        """Block (with short sleeps) until every chunk in the load area is attached."""
        deadline = time.perf_counter() + timeout
        while True:
            stats = self.update(focus)
            if stats.loaded == (2 * self.load_radius + 1) ** 2:
                return stats
            if time.perf_counter() >= deadline:
                raise TimeoutError(
                    f"Streaming preload timed out: {stats.loaded} chunks loaded, {stats.pending} pending"
                )
            time.sleep(0.002)

    def shutdown(self) -> None:
        """Stop the worker thread and remove all loaded chunks and colliders."""
        if self._closing:
            return
        self._closing = True
        for coord in list(self._loaded):
            self._unload(coord)
        self._requests.put(None)
        if self._worker.is_alive():
            self._worker.join(timeout=1.0)

    # -- internals ---------------------------------------------------------

    def _build_now(self, i: int, j: int) -> BuiltChunk:
        """Build a chunk on the main thread (fallback for the chunk under the car)."""
        data = build_chunk_data(i, j, self.seed)
        return BuiltChunk(
            coord=(i, j),
            near_np=make_boxes("near", data.near_boxes),
            far_np=make_boxes("far", data.far_boxes),
            colliders=data.colliders,
            buildings=data.buildings,
        )

    def _attach(self, built: BuiltChunk, fx: float, fy: float) -> None:
        coord = built.coord
        chunk_np = self.root.attachNewNode(f"chunk_{coord[0]}_{coord[1]}")
        near_np = built.near_np
        near_np.reparentTo(chunk_np)
        far_np = built.far_np
        far_np.reparentTo(chunk_np)

        colliders: list[NodePath] = []
        for name, center, size in built.colliders:
            node = BulletRigidBodyNode(name)
            node.addShape(BulletBoxShape(Vec3(size[0] / 2.0, size[1] / 2.0, size[2] / 2.0)))
            node.setFriction(0.8)
            col_np = chunk_np.attachNewNode(node)
            col_np.setPos(*center)
            self.world.attachRigidBody(node)
            colliders.append(col_np)

        chunk = LoadedChunk(
            coord=coord,
            node=chunk_np,
            near=near_np,
            far=far_np,
            colliders=colliders,
            buildings=built.buildings,
        )
        self._loaded[coord] = chunk
        self._update_visual(chunk, fx, fy)

    def _unload(self, coord: tuple[int, int]) -> None:
        chunk = self._loaded.pop(coord, None)
        if chunk is None:
            return
        for col_np in chunk.colliders:
            self.world.removeRigidBody(col_np.node())
        chunk.node.removeNode()

    def _update_visual(self, chunk: LoadedChunk, fx: float, fy: float) -> None:
        cx, cy = chunk_center(chunk.coord)
        dist = math.hypot(fx - cx, fy - cy)

        # LOD with hysteresis around lod_near_distance.
        near_limit = self.lod_near_distance
        if chunk.lod is None:
            lod = LOD_NEAR if dist <= near_limit else LOD_FAR
        elif chunk.lod == LOD_NEAR and dist > near_limit + self.lod_hysteresis:
            lod = LOD_FAR
        elif chunk.lod == LOD_FAR and dist < near_limit - self.lod_hysteresis:
            lod = LOD_NEAR
        else:
            lod = chunk.lod
        if lod != chunk.lod:
            chunk.lod = lod
            if lod == LOD_NEAR:
                chunk.near.show()
                chunk.far.hide()
            else:
                chunk.near.hide()
                chunk.far.show()

        # Distance culling: hide loaded chunks that are beyond view_distance.
        visible = dist <= self.view_distance
        if visible != chunk.visible or chunk.lod is None:
            chunk.visible = visible
            if visible:
                chunk.node.show()
            else:
                chunk.node.hide()


def _dist2(point: tuple[float, float], x: float, y: float) -> float:
    dx, dy = point[0] - x, point[1] - y
    return dx * dx + dy * dy
