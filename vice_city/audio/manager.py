"""Small audio manager: one looping music track, an engine loop, and interface effects.

The volume settings act on real sounds. The music gain is the master volume
times the music volume; each effect gain is the master volume times the effects
volume. The engine loop is an effect, and its level follows speed and throttle.
Missing audio or a missing sound device does not stop the game.
"""

from __future__ import annotations

from ..paths import asset_path
from .engine import EngineSound

SOUND_FILES = {
    "music": "music_loop.wav",
    "click": "ui_click.wav",
    "engine": "engine_loop.wav",
}


def _unit(value: float, default: float) -> float:
    """Clamp a volume to 0..1, with a fallback for bad values."""
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if number != number:  # NaN
        return default
    return max(0.0, min(1.0, number))


class AudioManager:
    """Load the sounds, play music and effects, and apply the volume settings."""

    def __init__(
        self,
        loader,
        *,
        master_volume: float = 1.0,
        music_volume: float = 0.7,
        effects_volume: float = 0.8,
    ) -> None:
        self._loader = loader
        self._music = None
        self._effects: dict[str, object] = {}
        self._music_playing = False
        self.music_gain = 0.0
        self.effects_gain = 0.0

        self.engine = EngineSound(None)
        music = self._load(SOUND_FILES["music"])
        if music is not None:
            self._music = music
        for name, filename in SOUND_FILES.items():
            if name == "music":
                continue
            sound = self._load(filename)
            if sound is None:
                continue
            if name == "engine":
                self.engine = EngineSound(sound)
            else:
                self._effects[name] = sound
        self.apply_volumes(master_volume, music_volume, effects_volume)

    @property
    def loaded(self) -> int:
        """Number of sounds that loaded from disk."""
        return (
            (1 if self._music is not None else 0)
            + (1 if self.engine.loaded else 0)
            + len(self._effects)
        )

    def _load(self, filename: str):
        try:
            return self._loader.loadSfx(str(asset_path("audio", filename)))
        except Exception as exc:  # no audio device or missing file: the game still runs
            print(f"Warning: could not load sound {filename}: {exc}")
            return None

    def apply_volumes(self, master: float, music: float, effects: float) -> None:
        """Set the gains now, including on sounds that are already playing."""
        master = _unit(master, 1.0)
        music = _unit(music, 0.7)
        effects = _unit(effects, 0.8)
        self.music_gain = round(master * music, 4)
        self.effects_gain = round(master * effects, 4)
        if self._music is not None:
            self._music.setVolume(self.music_gain)
        for sound in self._effects.values():
            sound.setVolume(self.effects_gain)
        self.engine.apply_gain(self.effects_gain)

    def start_music(self) -> None:
        """Start the looping music track when it is not already playing."""
        if self._music is None or self._music_playing:
            return
        self._music.setLoop(True)
        self._music.setVolume(self.music_gain)
        self._music.play()
        self._music_playing = True

    def stop_music(self) -> None:
        if self._music is not None and self._music_playing:
            self._music.stop()
            self._music_playing = False

    def start_engine(self) -> None:
        """Start the engine loop when the drive starts."""
        self.engine.start(self.effects_gain)

    def stop_engine(self) -> None:
        """Stop the engine loop in menus, pause, and settings."""
        self.engine.stop()

    def update_engine(
        self, speed_ms: float, throttle: float, dt: float, max_speed_ms: float
    ) -> None:
        """Follow the car speed and throttle with engine pitch and volume."""
        if max_speed_ms <= 0.0:
            speed_fraction = 0.0
        else:
            speed_fraction = min(1.0, abs(float(speed_ms)) / float(max_speed_ms))
        self.engine.update(speed_fraction, throttle, dt, self.effects_gain)

    def play_effect(self, name: str = "click") -> None:
        """Play an interface effect at the current effects gain."""
        sound = self._effects.get(name)
        if sound is None:
            return
        sound.setVolume(self.effects_gain)
        sound.play()

    def shutdown(self) -> None:
        self.stop_engine()
        self.stop_music()
        self._loader = None
