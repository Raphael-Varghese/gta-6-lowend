"""Application shell for stage 7 (M6): drive through a streamed procedural city with traffic."""

from __future__ import annotations

import json
import math
import statistics
import time
from pathlib import Path

from direct.showbase.ShowBase import ShowBase
from panda3d.core import ClockObject, WindowProperties

from . import APP_NAME, __version__
from .camera import FollowCamera
from .input import KeyboardInput
from .render.fps import FpsCounter, add_fps_task
from .render.hud import Hud
from .render.scene import build_test_scene
from .settings import Settings, load_settings, settings_path
from .vehicle.car import CarInputs
from .vehicle.physics import BulletCar
from .world.chunk import (
    BLOCK_MARGIN,
    CHUNK_SIZE,
    LAMP_ALONG,
    build_chunk_data,
    chunk_for_point,
)
from .traffic.road_graph import (
    DIRECTIONS,
    LANE_OFFSET,
    ROAD_HALF_WIDTH,
    ROAD_SPACING,
    is_on_road,
    lane_end,
    lane_start,
    left_of,
    make_transition,
    owner_chunk,
    right_of,
)
from .traffic.spawner import TrafficSystem
from .world.city_generator import BLOCK_GAP, CITY_SEED, MAX_HEIGHT, generate_buildings
from .world.streaming import StreamingWorld

BENCHMARK_WARMUP_SECONDS = 1.0
STREAMING_TEST_FRAME_SLEEP = 0.0005  # seconds, lets the worker thread run in self-test
LONG_DRIVE_DISTANCE = 10800.0  # metres: 5 minutes at 36 m/s (about 130 km/h)
LONG_DRIVE_STEP = 5.0  # metres per streaming update on the long drive check


class GameApp(ShowBase):
    """Panda3D application. Stage 7 streams the city and traffic around the car."""

    def __init__(self, settings: Settings, self_test: bool = False) -> None:
        super().__init__(windowType="none" if self_test else "onscreen")
        self.settings = settings
        self._self_test = self_test
        self._fps_task = None
        self._accumulator = 0.0

        self.car = BulletCar(self.render)
        self.scene = build_test_scene(self)
        self.scene.car_model.reparentTo(self.car.chassis)
        self.scene.car_model.setPos(0.0, 0.0, -self.car.tuning.rest_height)
        self.streaming = StreamingWorld(self.render, self.car.world)
        self.streaming.preload(self.car.get_state().position)
        self.traffic = TrafficSystem(self.render)
        self.traffic.preload(self.car.get_state().position, self.streaming.loaded_coords())

        if self_test:
            self._run_self_test()
            return

        self._apply_window_settings()
        self._apply_fps_cap()
        self.hud = Hud(self)
        self.hud.set_world_stats(self.streaming.stats)
        self._fps = FpsCounter(self.hud.fps_text)
        self._fps_task = add_fps_task(self.taskMgr, self._fps)
        self.follow_camera = FollowCamera(self.cam, self.car.chassis)
        self.follow_camera.snap()
        self.input = KeyboardInput(self, on_reset=self._reset_car)
        self.taskMgr.add(self._update, "car-update")
        self.accept("escape", self.userExit)

    def destroy(self) -> None:
        traffic = getattr(self, "traffic", None)
        if traffic is not None:
            traffic.shutdown()
        streaming = getattr(self, "streaming", None)
        if streaming is not None:
            streaming.shutdown()
        super().destroy()

    def _apply_window_settings(self) -> None:
        props = WindowProperties()
        props.setTitle(f"{APP_NAME} v{__version__} - traffic")
        if self.settings.width > 0 and self.settings.height > 0:
            props.setSize(self.settings.width, self.settings.height)
        if self.settings.fullscreen:
            props.setFullscreen(True)
        self.win.requestProperties(props)
        self.disableMouse()

    def _apply_fps_cap(self) -> None:
        if self.settings.fps_cap > 0:
            clock = ClockObject.getGlobalClock()
            clock.setMode(ClockObject.MLimited)
            clock.setFrameRate(self.settings.fps_cap)

    # -- game loop ---------------------------------------------------------

    def _update(self, task):
        clock = ClockObject.getGlobalClock()
        dt = min(clock.getDt(), 0.25)
        tuning = self.car.tuning
        inputs = self.input.inputs()

        self._accumulator += dt
        steps = 0
        while self._accumulator >= tuning.fixed_step and steps < tuning.max_steps_per_frame:
            self.car.apply_inputs(inputs, tuning.fixed_step)
            self.car.step(tuning.fixed_step)
            self._accumulator -= tuning.fixed_step
            steps += 1
        if steps == tuning.max_steps_per_frame:
            self._accumulator = 0.0  # drop the backlog after a long stall

        self.follow_camera.update(dt)
        state = self.car.get_state()
        self.hud.set_speed(state.speed_ms)
        stats = self.streaming.update(state.position)
        self.traffic.update(dt, state.position, self.streaming.loaded_coords())
        self.hud.set_world_stats(stats)
        self.hud.set_traffic_count(self.traffic.stats.cars)
        return task.cont

    def _reset_car(self) -> None:
        self.car.reset()
        self._accumulator = 0.0
        self.follow_camera.snap()
        position = self.car.get_state().position
        self.streaming.preload(position)
        self.traffic.preload(position, self.streaming.loaded_coords())

    # -- checks and benchmark ---------------------------------------------

    def _run_self_test(self) -> None:
        """Headless checks for the city layout, streaming, traffic, then driving and collision."""
        self._run_procedural_self_test()
        self._run_streaming_self_test()
        self._run_long_drive_self_test()
        self._run_traffic_self_test()
        self._run_physics_self_test()

    def _run_procedural_self_test(self) -> None:
        """Check the seeded city generator: determinism, bounds, gaps, variety."""
        block_min = BLOCK_MARGIN
        block_max = CHUNK_SIZE - BLOCK_MARGIN
        kwargs = {"block_min": block_min, "block_max": block_max, "chunk_size": CHUNK_SIZE}
        edge_min = block_min + BLOCK_GAP - 1e-6
        edge_max = block_max - BLOCK_GAP + 1e-6

        # 1) The same chunk and seed always give the same layout and chunk data.
        first = generate_buildings(3, -2, **kwargs)
        if first != generate_buildings(3, -2, **kwargs):
            raise RuntimeError("Procedural layout is not deterministic for the same chunk")
        if build_chunk_data(3, -2) != build_chunk_data(3, -2):
            raise RuntimeError("Chunk data is not deterministic")
        if generate_buildings(3, -2, seed=CITY_SEED + 1, **kwargs) == first:
            raise RuntimeError("A different world seed gave the same layout")

        # 2) Bounds, gaps, and height limits over 9x9 chunks around the origin.
        signatures = set()
        building_counts = set()
        heights = set()
        checked = 0
        for i in range(-4, 5):
            for j in range(-4, 5):
                checked += 1
                lots = generate_buildings(i, j, **kwargs)
                signatures.add(
                    tuple(
                        (lot.cx, lot.cy, lot.width, lot.depth, lot.height, lot.color_index, lot.is_plaza)
                        for lot in lots
                    )
                )
                buildings = [lot for lot in lots if not lot.is_plaza]
                building_counts.add(len(buildings))
                for lot in lots:
                    if lot.width < 1.0 or lot.depth < 1.0:
                        raise RuntimeError(f"Tiny lot in chunk ({i}, {j})")
                    if (
                        lot.cx - lot.width / 2.0 < edge_min
                        or lot.cx + lot.width / 2.0 > edge_max
                        or lot.cy - lot.depth / 2.0 < edge_min
                        or lot.cy + lot.depth / 2.0 > edge_max
                    ):
                        raise RuntimeError(f"Lot leaves the block or touches a sidewalk in chunk ({i}, {j})")
                    if lot.is_plaza:
                        if lot.facades:
                            raise RuntimeError(f"Plaza has window facades in chunk ({i}, {j})")
                    else:
                        if len(lot.facades) != 2:
                            raise RuntimeError(f"Building without two window facades in chunk ({i}, {j})")
                        if not 1.0 < lot.height <= MAX_HEIGHT:
                            raise RuntimeError(f"Building height out of range in chunk ({i}, {j}): {lot.height}")
                        heights.add(lot.height)
                for a in range(len(lots)):
                    for b in range(a + 1, len(lots)):
                        la, lb = lots[a], lots[b]
                        if (
                            abs(la.cx - lb.cx) < (la.width + lb.width) / 2.0 - 1e-6
                            and abs(la.cy - lb.cy) < (la.depth + lb.depth) / 2.0 - 1e-6
                        ):
                            raise RuntimeError(f"Two lots overlap in chunk ({i}, {j})")
        if len(signatures) < 70:
            raise RuntimeError(f"City layout repeats too much: {len(signatures)} designs in {checked} chunks")
        if len(building_counts) < 3:
            raise RuntimeError(f"Too little building-count variety: {sorted(building_counts)}")
        if len(heights) < 10:
            raise RuntimeError(f"Too little height variety: {len(heights)} distinct heights")

        # 3) Neighbouring chunks differ from each other.
        if generate_buildings(0, 0, **kwargs) == generate_buildings(1, 0, **kwargs):
            raise RuntimeError("Neighbouring chunks have the same layout")
        self._procedural_test_info = {
            "chunks_checked": checked,
            "distinct_designs": len(signatures),
            "building_counts": sorted(building_counts),
            "distinct_heights": len(heights),
        }

    def _run_streaming_self_test(self) -> None:
        streaming = self.streaming
        spawn = self.car.get_state().position
        stats = streaming.preload(spawn)

        # 1) A 3x3 grid around the car's chunk is loaded, with colliders.
        center = chunk_for_point(spawn.x, spawn.y)
        expected = {
            (center[0] + dx, center[1] + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
        }
        if streaming.loaded_coords() != expected:
            raise RuntimeError(f"Wrong chunks loaded at spawn: {sorted(streaming.loaded_coords())}")
        expected_colliders = sum(len(build_chunk_data(*c).colliders) for c in expected)
        if streaming.collider_count() != expected_colliders:
            raise RuntimeError(
                f"Wrong collider count: {streaming.collider_count()} vs {expected_colliders}"
            )
        if stats.loaded != 9:
            raise RuntimeError(f"Expected 9 loaded chunks, got {stats.loaded}")

        # 2) LOD switch and distance culling at known focus points.
        streaming.preload((50.0, 50.0))
        stats = streaming.update((50.0, 50.0))
        # 9 chunks centred at (-50..150, -50..150): 5 within 120 m, 4 at 141 m.
        if (stats.loaded, stats.near, stats.far, stats.hidden) != (9, 5, 4, 0):
            raise RuntimeError(
                f"Unexpected LOD counts at chunk centre: loaded={stats.loaded} near={stats.near} "
                f"far={stats.far} hidden={stats.hidden}"
            )
        own = streaming.get_chunk((0, 0))
        if own is None or own.near.isHidden() or not own.far.isHidden() or own.node.isHidden():
            raise RuntimeError("Near chunk does not show the near LOD only")
        far_chunk = streaming.get_chunk((1, 1))
        if far_chunk is None or not far_chunk.near.isHidden() or far_chunk.far.isHidden():
            raise RuntimeError("Diagonal chunk does not show the far LOD only")

        stats = streaming.update((0.0, 0.0))
        # Four chunks at 71 m (near), four at 158 m (far), one at 212 m (culled).
        if (stats.loaded, stats.near, stats.far, stats.hidden) != (9, 4, 4, 1):
            raise RuntimeError(
                f"Unexpected LOD counts at chunk corner: loaded={stats.loaded} near={stats.near} "
                f"far={stats.far} hidden={stats.hidden}"
            )
        culled = streaming.get_chunk((1, 1))
        if culled is None or not culled.node.isHidden():
            raise RuntimeError("Far corner chunk beyond view distance is not hidden")

        # Back to the chunk centre: the culled chunk is visible again.
        stats = streaming.update((50.0, 50.0))
        if stats.hidden != 0 or culled.node.isHidden():
            raise RuntimeError("Chunk did not come back after distance culling")

        # 3) Cross chunk borders while moving; prefetched chunks must be ready.
        focus = (0.0, -20.0)
        streaming.preload(focus)
        streaming_reset_ms = streaming.max_update_ms
        loaded_shortframes = 0
        max_attach = 0
        y = -20.0
        while y < 130.0:
            y += 1.0
            stats = streaming.update((0.0, y))
            max_attach = max(max_attach, stats.attached_this_frame)
            if stats.loaded != 9:
                loaded_shortframes += 1
            time.sleep(STREAMING_TEST_FRAME_SLEEP)
        end_coords = chunk_for_point(0.0, 130.0)
        expected_end = {
            (end_coords[0] + dx, end_coords[1] + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
        }
        if streaming.loaded_coords() != expected_end:
            raise RuntimeError(
                f"Wrong chunks after crossing borders: {sorted(streaming.loaded_coords())}"
            )
        expected_end_colliders = sum(len(build_chunk_data(*c).colliders) for c in expected_end)
        if streaming.collider_count() != expected_end_colliders:
            raise RuntimeError(
                f"Collider count after streaming: {streaming.collider_count()} vs {expected_end_colliders}"
            )
        if max_attach > streaming.max_attach_per_frame:
            raise RuntimeError(f"Attached {max_attach} chunks in one frame")
        if loaded_shortframes > 0:
            raise RuntimeError(f"{loaded_shortframes} frames had fewer than 9 chunks loaded")
        update_ms = streaming.max_update_ms
        if update_ms > 16.7:
            raise RuntimeError(f"Streaming update took {update_ms:.1f} ms (over one 60 FPS frame)")
        self._streaming_test_info = {
            "preload_update_max_ms": round(streaming_reset_ms, 3),
            "move_update_max_ms": round(update_ms, 3),
            "max_attach_per_frame": max_attach,
            "shortframes": loaded_shortframes,
        }

    def _run_long_drive_self_test(self) -> None:
        """Stream along a 10.8 km road (5 minutes at 36 m/s) and check for leaks."""
        streaming = self.streaming
        y = -20.0
        end_y = y + LONG_DRIVE_DISTANCE
        streaming.preload((0.0, y))
        steps_pending = 0
        max_loaded = 0
        max_ready = 0
        max_pending = 0
        max_attach = 0
        while y < end_y - 1e-9:
            y = min(y + LONG_DRIVE_STEP, end_y)
            stats = streaming.update((0.0, y))
            steps_pending += 1
            max_loaded = max(max_loaded, stats.loaded)
            max_ready = max(max_ready, stats.ready)
            max_pending = max(max_pending, stats.pending)
            max_attach = max(max_attach, stats.attached_this_frame)
            time.sleep(STREAMING_TEST_FRAME_SLEEP)

        # Let the last border settle, then check the loaded grid and colliders.
        deadline = time.perf_counter() + 2.0
        while True:
            stats = streaming.update((0.0, end_y))
            if stats.loaded == 9 or time.perf_counter() >= deadline:
                break
            time.sleep(0.002)
        center = chunk_for_point(0.0, end_y)
        expected = {
            (center[0] + dx, center[1] + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
        }
        if streaming.loaded_coords() != expected:
            raise RuntimeError(
                f"Wrong chunks after long drive: {sorted(streaming.loaded_coords())}"
            )
        expected_colliders = sum(len(build_chunk_data(*c).colliders) for c in expected)
        if streaming.collider_count() != expected_colliders:
            raise RuntimeError(
                f"Collider leak after long drive: {streaming.collider_count()} vs {expected_colliders}"
            )
        if max_loaded > 9:
            raise RuntimeError(f"Chunk leak during long drive: {max_loaded} loaded in one update")
        if max_attach > streaming.max_attach_per_frame:
            raise RuntimeError(f"Attached {max_attach} chunks in one long-drive update")
        if max_ready > 16:
            raise RuntimeError(f"Prefetch buffer grew too large: {max_ready} ready chunks")
        if max_pending > 25:
            raise RuntimeError(f"Request queue grew too large: {max_pending} pending chunks")
        self._long_drive_test_info = {
            "distance_m": LONG_DRIVE_DISTANCE,
            "updates": steps_pending,
            "max_loaded": max_loaded,
            "max_ready": max_ready,
            "max_pending": max_pending,
            "max_attach_per_frame": max_attach,
            "max_update_ms": round(streaming.max_update_ms, 3),
            "final_buildings": stats.buildings,
        }

    def _run_traffic_self_test(self) -> None:
        """Check lane geometry, spawning near the player, movement, and removal far behind."""
        # 1) Every straight, right, and left junction path joins the lanes and stays on the road.
        transitions_checked = 0
        for node in ((0, 0), (3, -2), (-4, 5)):
            bx, by = node[0] * ROAD_SPACING, node[1] * ROAD_SPACING
            for incoming in DIRECTIONS:
                incoming_end = lane_end(node, incoming)
                for outgoing in (incoming, right_of(incoming), left_of(incoming)):
                    curve = make_transition(node, incoming, outgoing)
                    outgoing_start = lane_start(node, outgoing)
                    if (
                        math.hypot(
                            curve.points[0][0] - incoming_end[0],
                            curve.points[0][1] - incoming_end[1],
                        )
                        > 1e-6
                    ):
                        raise RuntimeError("Junction path does not start at the incoming lane end")
                    if (
                        math.hypot(
                            curve.points[-1][0] - outgoing_start[0],
                            curve.points[-1][1] - outgoing_start[1],
                        )
                        > 1e-6
                    ):
                        raise RuntimeError("Junction path does not end at the outgoing lane start")
                    for px, py in curve.points:
                        if (
                            abs(px - bx) > ROAD_HALF_WIDTH + 1e-6
                            or abs(py - by) > ROAD_HALF_WIDTH + 1e-6
                        ):
                            raise RuntimeError("Junction path leaves the intersection")
                    chord = math.hypot(
                        outgoing_start[0] - incoming_end[0],
                        outgoing_start[1] - incoming_end[1],
                    )
                    if curve.length + 1e-9 < chord:
                        raise RuntimeError("Junction path is shorter than the straight line")
                    if outgoing == incoming and abs(curve.length - 2.0 * ROAD_HALF_WIDTH) > 1e-6:
                        raise RuntimeError("Straight junction path has the wrong length")
                    transitions_checked += 1

        # 2) Preload traffic around the spawn area: cars sit on right-hand lanes in the spawn ring.
        traffic = self.traffic
        focus = (0.0, -20.0)
        self.streaming.preload(focus)
        loaded = self.streaming.loaded_coords()
        traffic.preload(focus, loaded)
        if len(traffic.cars) != traffic.max_cars:
            raise RuntimeError(
                f"Expected {traffic.max_cars} traffic cars after preload, got {len(traffic.cars)}"
            )
        for car in traffic.cars:
            dist = math.hypot(car.x - focus[0], car.y - focus[1])
            if not (
                traffic.spawn_min_distance - 1e-6
                <= dist
                <= traffic.spawn_max_distance + 1e-6
            ):
                raise RuntimeError(f"Traffic car spawned {dist:.1f} m from the player")
            if car.curve is not None:
                raise RuntimeError("Traffic car did not spawn on a straight lane")
            rx, ry = right_of(car.direction)
            if car.direction[0] == 0:  # vertical road
                road_centre = round(car.x / ROAD_SPACING) * ROAD_SPACING
                offset = (car.x - road_centre) * rx
            else:  # horizontal road
                road_centre = round(car.y / ROAD_SPACING) * ROAD_SPACING
                offset = (car.y - road_centre) * ry
            if abs(offset - LANE_OFFSET) > 1e-6:
                raise RuntimeError(f"Traffic car is not on the right-hand lane: offset {offset:.2f} m")
            if owner_chunk(car.direction, car.x, car.y) not in loaded:
                raise RuntimeError("Traffic car spawned on a road chunk that is not loaded")
            if not is_on_road(car.x, car.y):
                raise RuntimeError("Traffic car spawned off the road")
        for a in range(len(traffic.cars)):
            for b in range(a + 1, len(traffic.cars)):
                ca, cb = traffic.cars[a], traffic.cars[b]
                if math.hypot(ca.x - cb.x, ca.y - cb.y) < traffic.min_spacing - 1e-6:
                    raise RuntimeError("Two traffic cars spawned too close together")

        # 3) Move for 3 seconds in 1/30 s steps with a wide loaded set, so no car is removed.
        dt = 1.0 / 30.0
        wide_loaded = {(i, j) for i in range(-4, 5) for j in range(-4, 5)}
        start_pose = {car: (car.x, car.y) for car in traffic.cars}
        steps = 90
        max_step = 0.0
        for _ in range(steps):
            before = {car: (car.x, car.y) for car in traffic.cars}
            traffic.update(dt, focus, wide_loaded)
            if len(traffic.cars) > traffic.max_cars:
                raise RuntimeError("Traffic car count went over the cap")
            for car in traffic.cars:
                if car not in before:
                    raise RuntimeError("A new traffic car appeared during the short move check")
                bx, by = before[car]
                step = math.hypot(car.x - bx, car.y - by)
                if step > max_step:
                    max_step = step
                if not is_on_road(car.x, car.y):
                    raise RuntimeError(
                        f"Traffic car left the road at ({car.x:.2f}, {car.y:.2f})"
                    )
        if set(traffic.cars) != set(start_pose):
            raise RuntimeError("Traffic cars were removed during the short move check")
        step_limit = traffic.max_speed * dt + 0.05
        if max_step > step_limit:
            raise RuntimeError(
                f"Traffic car jumped {max_step:.2f} m in one step (limit {step_limit:.2f} m)"
            )
        min_moved = None
        for car in traffic.cars:
            x0, y0 = start_pose[car]
            moved = math.hypot(car.x - x0, car.y - y0)
            if min_moved is None or moved < min_moved:
                min_moved = moved
            if moved < 15.0:
                raise RuntimeError(f"Traffic car moved only {moved:.2f} m in 3 seconds")

        # 4) Jump 400 m ahead: cars left behind must be removed and new cars spawn nearby.
        far_focus = (0.0, focus[1] + 400.0)
        self.streaming.preload(far_focus)
        far_loaded = self.streaming.loaded_coords()
        old_cars = list(traffic.cars)  # keep references, so a new car cannot reuse an old id
        traffic.update(0.05, far_focus, far_loaded)
        if any(any(car is old for old in old_cars) for car in traffic.cars):
            raise RuntimeError("Traffic cars far behind the player were not removed")
        for _ in range(20):
            traffic.update(0.1, far_focus, far_loaded)
        if not traffic.cars:
            raise RuntimeError("No new traffic cars spawned near the new player position")
        if len(traffic.cars) > traffic.max_cars:
            raise RuntimeError("Traffic car count went over the cap after respawning")
        for car in traffic.cars:
            dist = math.hypot(car.x - far_focus[0], car.y - far_focus[1])
            if dist > traffic.despawn_distance:
                raise RuntimeError(f"A traffic car stayed {dist:.1f} m from the player")
            if owner_chunk(car.direction, car.x, car.y) not in far_loaded:
                raise RuntimeError("A traffic car is on a road chunk that is not loaded")
            if not is_on_road(car.x, car.y):
                raise RuntimeError("A traffic car left the road after respawning")

        self._traffic_test_info = {
            "junction_paths_checked": transitions_checked,
            "cars_at_spawn": len(start_pose),
            "min_moved_m_3s": round(min_moved, 2),
            "max_step_m": round(max_step, 3),
            "cars_after_jump": len(traffic.cars),
            "max_update_ms": round(traffic.max_update_ms, 3),
        }

    def _run_physics_self_test(self) -> None:
        """Simulate a few seconds of driving without a window and check the result."""
        car = self.car
        dt = car.tuning.fixed_step
        spawn = car.get_state().position
        self.streaming.preload(spawn)

        def simulate(inputs: CarInputs, seconds: float) -> None:
            for _ in range(int(round(seconds / dt))):
                car.apply_inputs(inputs, dt)
                car.step(dt)

        def check_height(label: str, z: float) -> None:
            if not 0.4 < z < 1.4:
                raise RuntimeError(f"Car body height is wrong after {label}: z={z:.2f}")

        # Settle on the suspension.
        simulate(CarInputs(), 1.0)
        check_height("settle", car.get_state().position.z)

        # Throttle: the car moves forward (+Y) and gains speed.
        start = car.get_state()
        simulate(CarInputs(throttle=1.0), 3.0)
        state = car.get_state()
        if state.position.y - start.position.y < 5.0 or state.speed_ms < 3.0:
            raise RuntimeError(
                f"Car did not drive forward: moved {state.position.y - start.position.y:.2f} m, "
                f"speed {state.speed_ms:.2f} m/s"
            )
        check_height("throttle", state.position.z)

        # Brake: the car slows to a near stop.
        fast = abs(car.get_state().speed_ms)
        simulate(CarInputs(brake=1.0), 2.5)
        slow = abs(car.get_state().speed_ms)
        if fast < 8.0 or slow > 2.0:
            raise RuntimeError(f"Brake check failed: {fast:.1f} m/s to {slow:.1f} m/s")

        # Handbrake: the car slows down faster than coasting.
        car.reset()
        simulate(CarInputs(throttle=1.0), 3.0)
        fast = abs(car.get_state().speed_ms)
        simulate(CarInputs(handbrake=True), 1.0)
        slow = abs(car.get_state().speed_ms)
        if fast < 8.0 or slow > fast - 1.5:
            raise RuntimeError(f"Handbrake check failed: {fast:.1f} m/s to {slow:.1f} m/s")

        # Steering: right input turns the heading clockwise (negative).
        car.reset()
        simulate(CarInputs(throttle=1.0, steering=1.0), 2.5)
        if car.chassis.getH() > -0.2:
            raise RuntimeError(f"Car did not steer right: heading {car.chassis.getH():.2f}")
        check_height("steering", car.get_state().position.z)

        # Reset: the car is back at the spawn point.
        car.reset()
        final = car.get_state()
        sx, sy = car.tuning.spawn_position
        if abs(final.position.x - sx) > 0.01 or abs(final.position.y - sy) > 0.01:
            raise RuntimeError(f"Reset failed: {final.position}")
        if abs(final.speed_ms) > 0.01:
            raise RuntimeError(f"Reset did not stop the car: speed {final.speed_ms:.2f}")

        # Streamed building collision: find a procedural building in a loaded chunk
        # that sits on the west side of its block and is clear of the lamp posts.
        # Drive east from the road into its west wall.
        lamp_ys = (-80.0, -50.0, -20.0)
        target = None
        for ci, cj in ((0, -1), (1, -1), (-1, -1)):
            for name, (cx, cy, _cz), (w, _d, _h) in build_chunk_data(ci, cj).colliders:
                if name != "building" or cx - ci * CHUNK_SIZE > 50.0:
                    continue
                if any(abs(cy - ly) < 4.0 for ly in lamp_ys):
                    continue
                target = (ci, cj, cx, cy, w)
                break
            if target is not None:
                break
        if target is None:
            raise RuntimeError("No test building found near the spawn point")
        ci, cj, bx, by, bw = target
        wall_x = bx - bw / 2.0
        car.teleport(ci * CHUNK_SIZE + 3.0, by, -90.0)
        simulate(CarInputs(throttle=1.0), 3.0)
        wall = car.get_state()
        if wall.position.x > wall_x + 0.05:
            raise RuntimeError(f"Car passed through the building wall: x={wall.position.x:.2f}")
        if wall.position.x < wall_x - 3.0:
            raise RuntimeError(f"Car did not reach the building: x={wall.position.x:.2f}")
        if abs(wall.speed_ms) > 1.0:
            raise RuntimeError(f"Car did not stop at the wall: speed {wall.speed_ms:.2f}")
        check_height("building collision", wall.position.z)

        # Streamed lamp post collision: chunk (0, -1) west lamp at (6.4, -50).
        car.teleport(2.0, -50.0, -90.0)
        simulate(CarInputs(throttle=1.0), 1.5)
        lamp = car.get_state()
        if lamp.position.x > 6.4:
            raise RuntimeError(f"Car passed through the lamp post: x={lamp.position.x:.2f}")
        if lamp.position.x < 2.0:
            raise RuntimeError(f"Car did not move toward the lamp post: x={lamp.position.x:.2f}")

        car.reset()

    def start_benchmark(self, seconds: float, out_path: Path | None = None) -> None:
        """Measure frame times for `seconds` (after a warm-up), save the result, then quit."""
        clock = ClockObject.getGlobalClock()
        path = out_path or (settings_path().parent / "benchmark.json")
        state = {"warmup": 0.0, "elapsed": 0.0, "frames": []}

        def _task(task):
            dt = clock.getDt()
            if state["warmup"] < BENCHMARK_WARMUP_SECONDS:
                state["warmup"] += dt
                return task.cont
            state["frames"].append(dt)
            state["elapsed"] += dt
            if state["elapsed"] >= seconds:
                result = self._benchmark_result(state["frames"])
                result["out_path"] = str(path)
                try:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
                except OSError as exc:
                    result["save_error"] = str(exc)
                print(json.dumps(result, indent=2))
                self.userExit()
            return task.cont

        self.taskMgr.add(_task, "benchmark")

    def _benchmark_result(self, frames: list[float]) -> dict:
        ms = [dt * 1000.0 for dt in frames]
        if not ms:
            return {"error": "no frames measured"}
        return {
            "version": __version__,
            "window": [self.settings.width, self.settings.height],
            "fps_cap": self.settings.fps_cap,
            "frames": len(ms),
            "avg_frame_ms": round(statistics.fmean(ms), 3),
            "median_frame_ms": round(statistics.median(ms), 3),
            "min_frame_ms": round(min(ms), 3),
            "max_frame_ms": round(max(ms), 3),
            "avg_fps": round(1000.0 / statistics.fmean(ms), 1),
            "scene_triangles": self.scene.triangles,
            "chunks_loaded": self.streaming.stats.loaded,
            "buildings_loaded": self.streaming.stats.buildings,
            "traffic_cars": len(self.traffic.cars),
            "streaming_update_max_ms": round(self.streaming.max_update_ms, 3),
            "traffic_update_max_ms": round(self.traffic.max_update_ms, 3),
        }


def run(self_test: bool = False, benchmark: float = 0.0, benchmark_out: Path | None = None) -> int:
    """Start the application and return a process exit code."""
    app = GameApp(load_settings(), self_test=self_test)
    if self_test:
        try:
            app.taskMgr.step()
        finally:
            app.destroy()
        return 0
    if benchmark > 0:
        app.start_benchmark(benchmark, out_path=benchmark_out)
    app.run()
    return 0
