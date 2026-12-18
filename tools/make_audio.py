"""Generate the shell's small WAV audio files with no outside assets.

Run: python tools/make_audio.py

Files written under `assets/audio/`:
- music_loop.wav: 8 second seamless pad loop, 22050 Hz mono 16-bit.
- ui_click.wav: short click for menu buttons, 22050 Hz mono 16-bit.
"""

from __future__ import annotations

import math
import wave
from array import array
from pathlib import Path

SAMPLE_RATE = 22050
OUT_DIR = Path(__file__).resolve().parent.parent / "assets" / "audio"

MUSIC_SECONDS = 8.0
CHORD_SECONDS = 2.0
CHORDS = (
    (220.00, 261.63, 329.63),  # A minor
    (174.61, 220.00, 261.63),  # F major
    (130.81, 164.81, 196.00),  # C major
    (196.00, 246.94, 293.66),  # G major
)
CHORD_WEIGHTS = (0.36, 0.30, 0.24)

CLICK_SECONDS = 0.075


def _write_wav(path: Path, samples: array) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(samples.tobytes())


def make_music() -> array:
    """Soft chord pad. Each chord fades in and out, so the loop point is silent."""
    samples = array("h")
    total = int(MUSIC_SECONDS * SAMPLE_RATE)
    chord_len = int(CHORD_SECONDS * SAMPLE_RATE)
    for i in range(total):
        t = i / SAMPLE_RATE
        chord_index = int(t / CHORD_SECONDS) % len(CHORDS)
        local = t - chord_index * CHORD_SECONDS
        envelope = math.sin(math.pi * local / CHORD_SECONDS) ** 2
        value = 0.0
        for freq, weight in zip(CHORDS[chord_index], CHORD_WEIGHTS):
            value += weight * math.sin(2.0 * math.pi * freq * t)
        # A quiet low octave root and a single soft high note add body and air.
        root = CHORDS[chord_index][0] * 0.5
        value += 0.22 * math.sin(2.0 * math.pi * root * t)
        value += 0.08 * math.sin(2.0 * math.pi * root * 4.0 * t)
        # Keep the level low: this track sits under the game and menus.
        sample = int(11000.0 * envelope * value)
        samples.append(max(-32767, min(32767, sample)))
    return samples


def make_click() -> array:
    """Short descending click with a fast decay."""
    samples = array("h")
    total = int(CLICK_SECONDS * SAMPLE_RATE)
    phase = 0.0
    for i in range(total):
        t = i / SAMPLE_RATE
        progress = i / max(1, total - 1)
        freq = 880.0 - 420.0 * progress
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        envelope = (1.0 - progress) ** 2 * min(1.0, i / 30.0)
        sample = int(7000.0 * envelope * math.sin(phase))
        samples.append(max(-32767, min(32767, sample)))
    return samples


def main() -> None:
    music_path = OUT_DIR / "music_loop.wav"
    click_path = OUT_DIR / "ui_click.wav"
    _write_wav(music_path, make_music())
    _write_wav(click_path, make_click())
    print(f"Wrote {music_path} ({music_path.stat().st_size} bytes)")
    print(f"Wrote {click_path} ({click_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
