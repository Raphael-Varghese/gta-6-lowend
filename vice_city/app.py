"""Application shell for stage 3 (M2): drive the car on the test ground."""

from __future__ import annotations

import json
import statistics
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

BENCHMARK_WARMUP_SECONDS = 1.0


class GameApp(ShowBase):
    """Panda3D application. Stage 3 adds a drivable raycast car and follow camera."""

    def __init__(self, settings: Settings, self_test: bool = False) -> None:
        super().__init__(windowType="none" if self_test else "onscreen")
        self.settings = settings
        self._self_test = self_test
        self._fps_task = None
        self._accumulator = 0.0

        self.car = BulletCar(self.render)
        self.scene = build_test_scene(self, self.car.world)
        self.scene.car_model.reparentTo(self.car.chassis)
        self.scene.car_model.setPos(0.0, 0.0, -self.car.tuning.rest_height)

        if self_test:
            self._run_physics_self_test()
            return

        self._apply_window_settings()
        self._apply_fps_cap()
        self.hud = Hud(self)
        self._fps = FpsCounter(self.hud.fps_text)
        self._fps_task = add_fps_task(self.taskMgr, self._fps)
        self.follow_camera = FollowCamera(self.cam, self.car.chassis)
        self.follow_camera.snap()
        self.input = KeyboardInput(self, on_reset=self._reset_car)
        self.taskMgr.add(self._update, "car-update")
        self.accept("escape", self.userExit)

    def _apply_window_settings(self) -> None:
        props = WindowProperties()
        props.setTitle(f"{APP_NAME} v{__version__} - driving test")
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
        self.hud.set_speed(self.car.get_state().speed_ms)
        return task.cont

    def _reset_car(self) -> None:
        self.car.reset()
        self._accumulator = 0.0
        self.follow_camera.snap()

    # -- checks and benchmark ---------------------------------------------

    def _run_physics_self_test(self) -> None:
        """Simulate a few seconds of driving without a window and check the result."""
        car = self.car
        dt = car.tuning.fixed_step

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

        # City block collision: drive west into the amber building wall at x=-9.5.
        car.teleport(0.0, -18.0, 90.0)
        simulate(CarInputs(throttle=1.0), 4.0)
        wall = car.get_state()
        if wall.position.x < -9.5:
            raise RuntimeError(f"Car passed through the building wall: x={wall.position.x:.2f}")
        if wall.position.x > -2.0:
            raise RuntimeError(f"Car did not reach the building: x={wall.position.x:.2f}")
        if abs(wall.speed_ms) > 1.0:
            raise RuntimeError(f"Car did not stop at the wall: speed {wall.speed_ms:.2f}")
        check_height("building collision", wall.position.z)

        # Lamp post collision: drive east into the lamp pole at (6.4, -8).
        car.teleport(2.0, -8.0, -90.0)
        simulate(CarInputs(throttle=1.0), 2.0)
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
