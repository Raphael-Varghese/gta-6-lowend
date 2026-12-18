"""Keyboard controls for driving: throttle, brake, steering, handbrake, reset."""

from __future__ import annotations

from .vehicle.car import CarInputs

KEY_BINDINGS = {
    "throttle": ("w", "arrow_up"),
    "brake": ("s", "arrow_down"),
    "left": ("a", "arrow_left"),
    "right": ("d", "arrow_right"),
    "handbrake": ("space",),
}


class KeyboardInput:
    """Read the keyboard and turn it into `CarInputs`."""

    def __init__(self, showbase, on_reset=None) -> None:
        self._held: set[str] = set()
        self._on_reset = on_reset
        for keys in KEY_BINDINGS.values():
            for key in keys:
                showbase.accept(key, self._set_key, [key, True])
                showbase.accept(f"{key}-up", self._set_key, [key, False])
        if on_reset is not None:
            showbase.accept("r", self._press_reset)

    def _set_key(self, key: str, is_down: bool) -> None:
        if is_down:
            self._held.add(key)
        else:
            self._held.discard(key)

    def clear(self) -> None:
        """Forget held keys, for example when the game pauses or resumes."""
        self._held.clear()

    def _press_reset(self) -> None:
        self.clear()
        if self._on_reset is not None:
            self._on_reset()

    def _is_down(self, action: str) -> bool:
        return any(key in self._held for key in KEY_BINDINGS[action])

    def inputs(self) -> CarInputs:
        steering = 0.0
        if self._is_down("right"):
            steering += 1.0
        if self._is_down("left"):
            steering -= 1.0
        return CarInputs(
            throttle=1.0 if self._is_down("throttle") else 0.0,
            brake=1.0 if self._is_down("brake") else 0.0,
            steering=steering,
            handbrake=self._is_down("handbrake"),
        )
