"""Stream chunks around the car, with LOD levels, distance culling, and a distant LOD ring.

Near layer (detailed chunks, with colliders):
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

Distant LOD ring (Distant Horizons style):
- Every 100 m chunk also has a cheap LOD tile (`world/lod.py`): roads, a block
  pad, and one flat box per building. A second worker thread builds tiles
  inside `lod_radius` chunks of the car's chunk; the main thread attaches at
  most `max_lod_attach_per_frame` tiles per frame.
- A LOD tile is shown exactly when its detailed chunk is absent or hidden by
  distance culling, and is hidden while the detailed chunk is visible. So the
  world never has holes at the edge of the near grid or when draw distance
  hides a near chunk, and LOD tiles never overlap detailed geometry.
- With `lod_radius = 0` the far ring is off and everything behaves as before.
- LOD tiles have no Bullet colliders: the car can only hit loaded near chunks.
- View-frustum culling is Panda3D's built-in per-node culling: every tile and
  chunk mesh has a bounding volume, so nodes behind the camera are not drawn.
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
from .chunk import CHUNK_SIZE, build_chunk_data, chunk_center, chunk_for_point
from .city_generator import CITY_SEED
from .lod import lod_boxes

LOD_NEAR = "near"
LOD_FAR = "far"


def lod_view_distance(radius: int) -> float:
    """Return the fog-far distance for a LOD ring radius (0 = ring off)."""
    radius = int(radius)
    if radius <= 0:
        return 0.0
    return (radius + 1) * CHUNK_SIZE


def lod_ring_coords(center: tuple[int, int], radius: int) -> set[tuple[int, int]]:
    """Return the chunk coordinates inside a square LOD ring around `center`."""
    radius = int(radius)
    if radius <= 0:
        return set()
    return {
        (center[0] + dx, center[1] + dy)
        for dx in range(-radius, radius + 1)
        for dy in range(-radius, radius + 1)
    }


@dataclass
class StreamingStats:
    """Counters for the HUD and tests, from the last update."""

    center_chunk: tuple[int, int] = (0, 0)
    loaded: int = 0  # detailed chunks loaded (near layer)
    near: int = 0  # detailed chunk using its detailed mesh
    far: int = 0  # detailed chunk using its simple far mesh (inside the near layer)
    hidden: int = 0  # detailed chunks hidden by distance culling
    attached_this_frame: int = 0
    pending: int = 0
    ready: int = 0  # prefetched chunks built and waiting to attach
    buildings: int = 0  # buildings in the loaded chunks (plazas not counted)
    lod_chunks: int = 0  # distant LOD tiles attached inside the ring
    lod_visible: int = 0  # LOD tiles shown (detailed chunk absent or culled)
    lod_hidden: int = 0  # LOD tiles hidden because the detailed chunk is visible
    lod_pending: int = 0
    lod_ready: int = 0
    lod_attached_this_frame: int = 0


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
        lod_radius: int = 0,
        max_lod_attach_per_frame: int = 2,
        seed: int = CITY_SEED,
    ) -> None:
        self.root = parent.attachNewNode("world_chunks")
        self.lod_root = parent.attachNewNode("world_lod")
        self.world = world
        self.seed = seed
        self.load_radius = load_radius
        self.prefetch_radius = max(prefetch_radius, load_radius)
        self.lod_near_distance = lod_near_distance
        self.lod_hysteresis = lod_hysteresis
        self.view_distance = view_distance
        self.max_attach_per_frame = max_attach_per_frame
        self.lod_radius = max(0, int(lod_radius))
        self.max_lod_attach_per_frame = max(1, int(max_lod_attach_per_frame))

        # Near layer state.
        self._loaded: dict[tuple[int, int], LoadedChunk] = {}
        self._ready: dict[tuple[int, int], BuiltChunk] = {}
        self._pending: set[tuple[int, int]] = set()
        self._requests: queue.Queue = queue.Queue()
        self._results: queue.Queue = queue.Queue()

        # Distant LOD ring state.
        self._lod_loaded: dict[tuple[int, int], NodePath] = {}
        self._lod_ready: dict[tuple[int, int], NodePath] = {}
        self._lod_pending: set[tuple[int, int]] = set()
        self._lod_requests: queue.Queue = queue.Queue()
        self._lod_results: queue.Queue = queue.Queue()

        self._closing = False
        self._worker = threading.Thread(target=self._worker_loop, name="chunk-loader", daemon=True)
        self._worker.start()
        self._lod_worker = threading.Thread(target=self._lod_worker_loop, name="lod-loader", daemon=True)
        self._lod_worker.start()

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

    def _lod_worker_loop(self) -> None:
        while True:
            coord = self._lod_requests.get()
            if coord is None:
                break
            try:
                built: NodePath | Exception = make_boxes("lod", lod_boxes(coord[0], coord[1], self.seed))
            except Exception as exc:  # keep the worker alive; report on the main thread
                built = exc
            self._lod_results.put((coord, built))

    # -- public interface --------------------------------------------------

    @property
    def max_update_ms(self) -> float:
        """Longest main-thread update time seen so far (milliseconds)."""
        return self._max_update_ms

    @property
    def lod_view_distance(self) -> float:
        """Fog-far distance for the LOD ring in metres, or 0 when the ring is off."""
        return lod_view_distance(self.lod_radius)

    def set_lod_radius(self, radius: int) -> None:
        """Turn the distant LOD ring on (radius >= 1 chunks) or off (0)."""
        self.lod_radius = max(0, int(radius))

    def loaded_coords(self) -> set[tuple[int, int]]:
        return set(self._loaded)

    def lod_coords(self) -> set[tuple[int, int]]:
        """Chunk coordinates that currently have an attached distant LOD tile."""
        return set(self._lod_loaded)

    def get_chunk(self, coord: tuple[int, int]) -> LoadedChunk | None:
        return self._loaded.get(coord)

    def get_lod_node(self, coord: tuple[int, int]) -> NodePath | None:
        """Return the attached LOD tile node for `coord`, or None when not attached."""
        return self._lod_loaded.get(coord)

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

        # LOD switch and distance culling for every loaded near chunk.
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

        # -- distant LOD ring ------------------------------------------------
        lod_wanted = lod_ring_coords(center, self.lod_radius)

        # Collect finished LOD tiles; drop ones that are no longer wanted.
        while True:
            try:
                coord, built = self._lod_results.get_nowait()
            except queue.Empty:
                break
            self._lod_pending.discard(coord)
            if isinstance(built, Exception):
                raise RuntimeError(f"LOD chunk {coord} build failed: {built}")
            if coord in lod_wanted and coord not in self._lod_loaded:
                self._lod_ready[coord] = built
            else:
                built.removeNode()

        # Request LOD tiles that are not attached, ready, or pending.
        for coord in lod_wanted:
            if coord in self._lod_loaded or coord in self._lod_ready or coord in self._lod_pending:
                continue
            self._lod_pending.add(coord)
            self._lod_requests.put(coord)

        # Drop ready tiles and unload attached tiles that left the ring.
        for coord in [c for c in self._lod_ready if c not in lod_wanted]:
            self._lod_ready.pop(coord).removeNode()
        for coord in [c for c in self._lod_loaded if c not in lod_wanted]:
            self._lod_loaded.pop(coord).removeNode()

        # Attach ready LOD tiles, nearest first, within the frame budget.
        lod_attached = 0
        missing_lod = sorted(
            (c for c in lod_wanted if c not in self._lod_loaded),
            key=lambda c: _dist2(chunk_center(c), fx, fy),
        )
        for coord in missing_lod:
            if lod_attached >= self.max_lod_attach_per_frame:
                break
            node = self._lod_ready.pop(coord, None)
            if node is None:
                continue
            node.reparentTo(self.lod_root)
            self._lod_loaded[coord] = node
            lod_attached += 1

        # Show a LOD tile only where the detailed chunk is absent or culled.
        for coord, node in self._lod_loaded.items():
            near_chunk = self._loaded.get(coord)
            if near_chunk is not None and near_chunk.visible:
                node.hide()
                stats.lod_hidden += 1
            else:
                node.show()
                stats.lod_visible += 1
        stats.lod_chunks = len(self._lod_loaded)
        stats.lod_pending = len(self._lod_pending)
        stats.lod_ready = len(self._lod_ready)
        stats.lod_attached_this_frame = lod_attached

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

    def preload_lod(self, focus, timeout: float = 5.0) -> StreamingStats:
        """Block until every distant LOD tile in the ring is attached (or the ring is off)."""
        deadline = time.perf_counter() + timeout
        expected = (2 * self.lod_radius + 1) ** 2 if self.lod_radius > 0 else 0
        while True:
            stats = self.update(focus)
            if stats.lod_chunks == expected and stats.lod_pending == 0:
                return stats
            if time.perf_counter() >= deadline:
                raise TimeoutError(
                    f"LOD preload timed out: {stats.lod_chunks}/{expected} tiles attached, "
                    f"{stats.lod_pending} pending, radius {self.lod_radius}"
                )
            time.sleep(0.002)

    def shutdown(self) -> None:
        """Stop the worker threads and remove all loaded chunks, LOD tiles, and colliders."""
        if self._closing:
            return
        self._closing = True
        for coord in list(self._loaded):
            self._unload(coord)
        for coord in list(self._lod_loaded):
            self._lod_loaded.pop(coord).removeNode()
        for coord in list(self._lod_ready):
            self._lod_ready.pop(coord).removeNode()
        self.lod_root.removeNode()
        for requests in (self._requests, self._lod_requests):
            requests.put(None)
        for worker in (self._worker, self._lod_worker):
            if worker.is_alive():
                worker.join(timeout=1.0)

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
