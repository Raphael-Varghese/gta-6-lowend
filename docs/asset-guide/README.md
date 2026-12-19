# Asset Guide

This file lists every asset under `assets/`. Add one row before a new asset enters the repository.

| File | Type | Source | License | Notes |
| --- | --- | --- | --- | --- |
| `assets/models/car.glb` | Model | Made by this project with `tools/make_car_glb.py` | MIT (same as this repository) | Low-poly test car: boxes and cylinders only, no textures. 46 KB, 656 triangles. |
| `assets/audio/music_loop.wav` | Audio | Made by this project with `tools/make_audio.py` | MIT (same as this repository) | 8 second looping chord pad for the shell and menus. Synthesized sine waves, no samples. 22050 Hz mono 16-bit, 352,844 bytes. |
| `assets/audio/ui_click.wav` | Audio | Made by this project with `tools/make_audio.py` | MIT (same as this repository) | Short menu click. Synthesized sine wave, no samples. 22050 Hz mono 16-bit, 3,350 bytes. |
| `assets/audio/engine_loop.wav` | Audio | Made by this project with `tools/make_audio.py` | MIT (same as this repository) | 2 second seamless engine loop: 75 Hz base tone with harmonics and a half-speed pulse. The game changes pitch with the playback rate. Synthesized sine waves, no samples. 22050 Hz mono 16-bit, 88,244 bytes. |

## Assets made in code

These are not files under `assets/`, but are built at run time by this project's code and use the MIT license:

- Flat ground: `CardMaker` in `vice_city/render/scene.py`.
- Test lamp: colored boxes in `vice_city/render/scene.py` and `vice_city/render/shapes.py`.

## Rebuilding the car model

```bash
python tools/make_car_glb.py
```

The script rewrites `assets/models/car.glb` with the same geometry. Edit the script, not the `.glb` file directly.

## Rebuilding the audio files

```bash
python tools/make_audio.py
```

The script rewrites `assets/audio/music_loop.wav`, `assets/audio/ui_click.wav`, and `assets/audio/engine_loop.wav` with the same sound. Edit the script, not the `.wav` files directly.
