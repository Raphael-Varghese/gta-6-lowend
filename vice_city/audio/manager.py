"""Small audio manager: one looping music track and interface effects.

The shell's volume settings act on real sounds. The music gain is the master
volume times the music volume; each effect gain is the master volume times the
effects volume. Missing audio or a missing sound device does not stop the game.
"""

from __future__ import annotations

from ..paths import asset_path

SOUND_FILES = {
    "music": "music_loop.wav",
    "click": "ui_click.wav",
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
    """Load the shell sounds, play them, and apply master/music/effects volumes."""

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

        music = self._load(SOUND_FILES["music"])
        if music is not None:
            self._music = music
        for name, filename in SOUND_FILES.items():
            if name == "music":
                continue
            sound = self._load(filename)
            if sound is not None:
                self._effects[name] = sound
        self.apply_volumes(master_volume, music_volume, effects_volume)

    @property
    def loaded(self) -> int:
        """Number of sounds that loaded from disk."""
        return (1 if self._music is not None else 0) + len(self._effects)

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

    def start_music(self) -> None:
        """Start the looping menu track when it is not already playing."""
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

    def play_effect(self, name: str = "click") -> None:
        """Play an interface effect at the current effects gain."""
        sound = self._effects.get(name)
        if sound is None:
            return
        sound.setVolume(self.effects_gain)
        sound.play()

    def shutdown(self) -> None:
        self.stop_music()
        self._loader = None
