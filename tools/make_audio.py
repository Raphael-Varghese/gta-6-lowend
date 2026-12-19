"""Generate the game's small WAV audio files with no outside assets.

Run: python tools/make_audio.py

Files written under `assets/audio/`:
- music_loop.wav: 8 second seamless pad loop, 22050 Hz mono 16-bit.
- ui_click.wav: short click for menu buttons, 22050 Hz mono 16-bit.
- engine_loop.wav: 2 second seamless engine loop, 22050 Hz mono 16-bit.
- music_drive.wav: 8 second seamless synthwave loop for the second radio station.
- delivery_chime.wav: short two-tone chime for delivery pickups and drop-offs.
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

ENGINE_SECONDS = 2.0
ENGINE_BASE_HZ = 75.0  # integer cycles in the loop, so the loop point is seamless

DRIVE_SECONDS = 8.0
DRIVE_STEP_SECONDS = 0.125  # one sixteenth note at 120 BPM
# Four 2 second chords: A minor, F major, C major, G major.
DRIVE_CHORDS = (
    (110.00, (220.00, 261.75, 329.625)),  # A2 bass, A3 C4 E4 arpeggio
    (87.25, (174.625, 220.00, 261.75)),  # F2 bass, F3 A3 C4 arpeggio
    (130.875, (261.75, 329.625, 392.00)),  # C3 bass, C4 E4 G4 arpeggio
    (98.00, (196.00, 246.875, 293.75)),  # G2 bass, G3 B3 D4 arpeggio
)

CHIME_SECONDS = 0.45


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


def make_engine() -> array:
    """Engine tone: 75 Hz base with harmonics and a half-speed pulse.

    The pitch is changed at run time by the playback rate, so this loop is
    recorded at the idle rate of 1.0. All tones are whole cycles per loop.
    """
    samples = array("h")
    total = int(ENGINE_SECONDS * SAMPLE_RATE)
    for i in range(total):
        t = i / SAMPLE_RATE
        phase = 2.0 * math.pi * ENGINE_BASE_HZ * t
        value = (
            0.50 * math.sin(phase)
            + 0.28 * math.sin(2.0 * phase + 0.4)
            + 0.16 * math.sin(3.0 * phase + 0.9)
            + 0.09 * math.sin(4.0 * phase + 0.2)
            + 0.05 * math.sin(5.0 * phase + 1.3)
            + 0.25 * math.sin(0.5 * phase)
        )
        pulse = 0.75 + 0.25 * math.sin(0.5 * phase)
        sample = int(8000.0 * pulse * value / 1.33)
        samples.append(max(-32767, min(32767, sample)))
    return samples


def make_drive_music() -> array:
    """Synthwave loop: a bass line and a 16th-note arpeggio over four chords.

    Every frequency is a multiple of 0.125 Hz, so each tone has a whole number
    of cycles in the 8 second loop and the loop point is seamless. A 3 ms fade
    at each edge removes the last tiny step.
    """
    total = int(DRIVE_SECONDS * SAMPLE_RATE)
    buf = [0.0] * total
    step_len = int(0.12 * SAMPLE_RATE)
    beat_len = int(0.46 * SAMPLE_RATE)
    chord_seconds = DRIVE_SECONDS / len(DRIVE_CHORDS)
    for chord_index, (bass_hz, triad) in enumerate(DRIVE_CHORDS):
        chord_start = chord_index * chord_seconds
        # Arpeggio: one triad note per sixteenth note.
        steps = int(chord_seconds / DRIVE_STEP_SECONDS)
        for k in range(steps):
            start = int((chord_start + k * DRIVE_STEP_SECONDS) * SAMPLE_RATE)
            freq = triad[k % len(triad)]
            phase_step = 2.0 * math.pi * freq / SAMPLE_RATE
            for i in range(step_len):
                if start + i >= total:
                    break
                t = i / SAMPLE_RATE
                env = math.exp(-t / 0.045) * min(1.0, t / 0.004)
                buf[start + i] += 0.22 * env * math.sin(phase_step * i)
        # Bass: root (and the fifth on the last beat) per beat.
        for beat in range(4):
            start = int((chord_start + beat * 0.5) * SAMPLE_RATE)
            freq = bass_hz if beat < 3 else bass_hz * 1.5
            phase_step = 2.0 * math.pi * freq / SAMPLE_RATE
            for i in range(beat_len):
                if start + i >= total:
                    break
                t = i / SAMPLE_RATE
                env = math.exp(-t / 0.18) * min(1.0, t / 0.008)
                wave = math.sin(phase_step * i) + 0.35 * math.sin(2.0 * phase_step * i)
                buf[start + i] += 0.30 * env * wave
    peak = max(abs(value) for value in buf) or 1.0
    scale = 9000.0 / peak
    fade = int(0.003 * SAMPLE_RATE)
    samples = array("h")
    for i, value in enumerate(buf):
        edge = min(1.0, (i + 1) / fade, (total - i) / fade)
        sample = int(scale * value * edge)
        samples.append(max(-32767, min(32767, sample)))
    return samples


def make_chime() -> array:
    """Short rising two-tone chime for a delivery pickup or drop-off."""
    total = int(CHIME_SECONDS * SAMPLE_RATE)
    tones = ((0.0, 0.16, 659.25), (0.12, 0.33, 880.0))
    buf = [0.0] * total
    for offset, length, freq in tones:
        start = int(offset * SAMPLE_RATE)
        count = int(length * SAMPLE_RATE)
        phase_step = 2.0 * math.pi * freq / SAMPLE_RATE
        for i in range(count):
            if start + i >= total:
                break
            t = i / SAMPLE_RATE
            env = math.exp(-t / 0.085) * min(1.0, t / 0.004)
            buf[start + i] += env * math.sin(phase_step * i)
    peak = max(abs(value) for value in buf) or 1.0
    scale = 9000.0 / peak
    samples = array("h")
    for value in buf:
        sample = int(scale * value)
        samples.append(max(-32767, min(32767, sample)))
    return samples


def main() -> None:
    files = (
        ("music_loop.wav", make_music),
        ("ui_click.wav", make_click),
        ("engine_loop.wav", make_engine),
        ("music_drive.wav", make_drive_music),
        ("delivery_chime.wav", make_chime),
    )
    for filename, builder in files:
        path = OUT_DIR / filename
        _write_wav(path, builder())
        print(f"Wrote {path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
