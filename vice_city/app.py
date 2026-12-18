"""Application shell for stage 5 (M4): drive on streamed city chunks."""

from __future__ import annotations

import json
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
from .world.chunk import build_chunk_data, chunk_for_point
from .world.streaming import StreamingWorld

BENCHMARK_WARMUP_SECONDS = 1.0
STREAMING_TEST_FRAME_SLEEP = 0.0005  # seconds, lets the worker thread run in self-test


class GameApp(ShowBase):
    """Panda3D application. Stage 5 streams city chunks around the car."""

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
        streaming = getattr(self, "streaming", None)
        if streaming is not None:
            streaming.shutdown()
        super().destroy()

    def _apply_window_settings(self) -> None:
        props = WindowProperties()
        props.setTitle(f"{APP_NAME} v{__version__} - streaming city")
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
        self.hud.set_world_stats(stats)
        return task.cont

    def _reset_car(self) -> None:
        self.car.reset()
        self._accumulator = 0.0
        self.follow_camera.snap()
        self.streaming.preload(self.car.get_state().position)

    # -- checks and benchmark ---------------------------------------------

    def _run_self_test(self) -> None:
        """Headless checks for streaming, then driving and collision."""
        self._run_streaming_self_test()
        self._run_physics_self_test()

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
        if streaming.collider_count() != expected_colliders:
            raise RuntimeError(
                f"Collider count after streaming: {streaming.collider_count()} vs {expected_colliders}"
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

        # Streamed building collision: chunk (0, -1) SW building spans
        # x in [13.5, 45.5], y in [-85.5, -55.5]; drive east into its west wall.
        car.teleport(4.0, -70.5, -90.0)
        simulate(CarInputs(throttle=1.0), 3.0)
        wall = car.get_state()
        if wall.position.x > 13.5:
            raise RuntimeError(f"Car passed through the building wall: x={wall.position.x:.2f}")
        if wall.position.x < 6.0:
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
            "streaming_update_max_ms": round(self.streaming.max_update_ms, 3),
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
