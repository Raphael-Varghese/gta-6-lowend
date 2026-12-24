# Asset Guide

This file lists every asset under `assets/`. Add one row before a new asset enters the repository.

| File | Type | Source | License | Notes |
| --- | --- | --- | --- | --- |
| `assets/models/car.glb` | Model | Made by this project with `tools/make_car_glb.py` | MIT (same as this repository) | Player car: lofted body, glass canopy, lights, wing, and four wheels. Vertex colours only, one white material, no textures, no normal maps. 81,720 bytes, 1,146 triangles (body 506; four wheels of 160). Nodes: `PlayerCar`, `Body`, `Wheel_FL`, `Wheel_FR`, `Wheel_RL`, `Wheel_RR`. |
| `assets/audio/music_loop.wav` | Audio | Made by this project with `tools/make_audio.py` | MIT (same as this repository) | 8 second looping chord pad for the shell and menus. Synthesized sine waves, no samples. 22050 Hz mono 16-bit, 352,844 bytes. |
| `assets/audio/ui_click.wav` | Audio | Made by this project with `tools/make_audio.py` | MIT (same as this repository) | Short menu click. Synthesized sine wave, no samples. 22050 Hz mono 16-bit, 3,350 bytes. |
| `assets/audio/engine_loop.wav` | Audio | Made by this project with `tools/make_audio.py` | MIT (same as this repository) | 2 second seamless engine loop: 75 Hz base tone with harmonics and a half-speed pulse. The game changes pitch with the playback rate. Synthesized sine waves, no samples. 22050 Hz mono 16-bit, 88,244 bytes. |
| `assets/audio/music_drive.wav` | Audio | Made by this project with `tools/make_audio.py` | MIT (same as this repository) | 8 second seamless synthwave loop for the second radio station (Neon 84): bass line and 16th-note arpeggio over four chords. Frequencies are multiples of 0.125 Hz, so every tone has whole cycles in the loop. Synthesized sine waves, no samples. 22050 Hz mono 16-bit, 352,844 bytes. |
| `assets/audio/delivery_chime.wav` | Audio | Made by this project with `tools/make_audio.py` | MIT (same as this repository) | Short rising two-tone chime (E5 then A5, 0.45 s) for delivery pickups and dropoffs. Synthesized sine waves, no samples. 22050 Hz mono 16-bit, 19,888 bytes. |

## Assets made in code

These are not files under `assets/`, but are built at run time by this project's code and use the MIT license:

- Scene shaders: `vice_city/render/shaders/tint.vert.glsl` and `tint.frag.glsl`. GLSL 1.20, written by this project, vertex colours only, no textures or PBR inputs. Copied into the EXE by `GTA6LowEnd.spec`.
- Sky dome: 288-triangle gradient dome, cloud streaks, and sun disc in `vice_city/render/sky.py`, built with `make_gradient_triangles` in `vice_city/render/shapes.py`.
- Flat ground: one colored box in `vice_city/render/scene.py` (8 km square under the 3x3 detailed chunks and the distant LOD ring).
- City blocks: colored boxes built at run time with `make_boxes` in `vice_city/render/shapes.py`.
- Traffic cars: six body styles (sedan 722 triangles, hatchback 740, van 740, pickup 766, SUV 776, sports 872) built from pure triangle data in `vice_city/render/vehicle_mesh.py` and turned into scene nodes in `vice_city/render/models.py`. Twelve paint colours (72 combinations) are listed in `vice_city/traffic/spawner.py`.
- Distant LOD tiles: one light mesh per 100 m chunk (road strips, a block pad, and one flat box per building or plaza; 84 to 120 triangles) built from `vice_city/world/lod.py` with `make_boxes`. No textures, no colliders.
- Interface: no image files and no extra fonts. The loading screen, HUD panels, minimap frames, menu overlays, highlight bands, and button pills are flat colored DirectFrames and DirectButtons drawn with `PGFrameStyle.TFlat` in `vice_city/render/loading.py`, `vice_city/render/hud.py`, `vice_city/render/minimap.py`, and `vice_city/ui/menus.py`. All text uses Panda3D's built-in default font.
- Pedestrians: articulated 9-part figures (17 boxes, 204 triangles) built with `make_boxes` in `vice_city/pedestrians/rig.py`; colors are in `vice_city/pedestrians/system.py`; walk, hurry, and idle pose curves are in `vice_city/pedestrians/anim.py`.
- Minimap: DirectGUI frames and an on-screen "N" text in `vice_city/render/minimap.py`.
- Mission marker: a dotted ring and a floating beacon built with `make_boxes` in `vice_city/render/markers.py`.

## Rebuilding the car model

```bash
python tools/make_car_glb.py
```

The script rewrites `assets/models/car.glb` from the triangle data in `vice_city/render/vehicle_mesh.py`. The output is deterministic: the same code gives the same bytes. Edit the builder modules, not the `.glb` file directly.

## Rebuilding the audio files

```bash
python tools/make_audio.py
```

The script rewrites `assets/audio/music_loop.wav`, `assets/audio/ui_click.wav`, `assets/audio/engine_loop.wav`, `assets/audio/music_drive.wav`, and `assets/audio/delivery_chime.wav` with the same sound. Edit the script, not the `.wav` files directly.
