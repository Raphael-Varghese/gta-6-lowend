"""Application shell for stage 2 (M1): show the test scene and the FPS counter."""

from __future__ import annotations

import json
import statistics
from pathlib import Path

from direct.showbase.ShowBase import ShowBase
from panda3d.core import ClockObject, WindowProperties

from . import APP_NAME, __version__
from .render.fps import FpsCounter, add_fps_task
from .render.scene import build_hud, build_test_scene
from .settings import Settings, load_settings, settings_path

BENCHMARK_WARMUP_SECONDS = 1.0


class GameApp(ShowBase):
    """Panda3D application. Stage 2 shows one test scene with an FPS counter."""

    def __init__(self, settings: Settings, self_test: bool = False) -> None:
        super().__init__(windowType="none" if self_test else "onscreen")
        self.settings = settings
        self._self_test = self_test
        self._fps_task = None

        self.scene = build_test_scene(self)

        if self_test:
            if self.scene.triangles <= 0:
                raise RuntimeError("Test scene has no triangles: the car model did not load.")
            return

        self._apply_window_settings()
        self._apply_fps_cap()
        self._hud_text = build_hud(self)
        self._fps = FpsCounter(self._hud_text)
        self._fps_task = add_fps_task(self.taskMgr, self._fps)
        self.accept("escape", self.userExit)

    def _apply_window_settings(self) -> None:
        props = WindowProperties()
        props.setTitle(f"{APP_NAME} v{__version__} - test scene")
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
