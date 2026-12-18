"""FPS counter: smooth frame time, shown as text and used by the benchmark."""

from __future__ import annotations

from panda3d.core import ClockObject, TextNode

SMOOTHING = 0.1
TEXT_INTERVAL = 0.25


class FpsCounter:
    """Track a smoothed frame time and update one OnscreenText line."""

    def __init__(self, text: TextNode) -> None:
        self._text = text
        self.avg_dt: float | None = None
        self._since_text = 0.0

    def update(self, dt: float) -> None:
        dt = min(max(dt, 0.0), 0.5)
        self.avg_dt = dt if self.avg_dt is None else self.avg_dt * (1 - SMOOTHING) + dt * SMOOTHING
        self._since_text += dt
        if self._since_text >= TEXT_INTERVAL:
            self._since_text = 0.0
            frame_ms = self.avg_dt * 1000.0
            fps = 1.0 / self.avg_dt if self.avg_dt > 0 else 0.0
            self._text.setText(f"FPS: {fps:.0f}   frame: {frame_ms:.1f} ms")


def add_fps_task(task_mgr, counter: FpsCounter):
    """Run `counter.update` once per frame. Call `remove()` on the task to stop."""
    clock = ClockObject.getGlobalClock()

    def _task(task):
        counter.update(clock.getDt())
        return task.cont

    return task_mgr.add(_task, "fps-counter")
