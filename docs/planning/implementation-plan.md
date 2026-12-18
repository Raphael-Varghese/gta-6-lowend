# Game Code Implementation Plan

This plan describes how the first playable build will be written. It starts with the smallest playable slice: one car, one road, one camera, on the target laptop. Each milestone is playable or measurable before the next one starts.

## Rules for the build

- Run and measure on the target laptop before adding a costly system.
- Use only assets with a license that allows this use. Do not include assets from GTA.
- Keep gameplay logic separate from rendering and physics so systems can be tested alone.
- Build one small vertical slice first, then widen the world.
- Every milestone ends with a frame-time and memory number on the target laptop.

## Folder layout (planned)

```text
vice_city/
├── main.py                 # entry point: load settings, start the app
├── app.py                  # application shell, main loop, state machine
├── settings.py             # load/save settings file, defaults
├── input.py                # keyboard, mouse, gamepad mapping
├── camera.py               # third-person follow camera
├── vehicle/
│   ├── car.py              # car state and controls
│   ├── physics.py          # Bullet rigid body + raycast vehicle
│   └── tuning.py           # handling numbers in one place
├── world/
│   ├── streaming.py        # load/unload chunks around the player
│   ├── chunk.py            # one world region: terrain, roads, props
│   ├── roads.py            # road network data
│   └── city_generator.py   # procedural filler for city blocks
├── render/
│   ├── pipeline.py         # render settings, culling, LOD levels
│   └── shaders/            # GLSL files
├── traffic/
│   ├── vehicle_ai.py       # simple lane-following drivers
│   └── spawner.py          # spawn/despawn near the player
├── audio/
│   └── manager.py          # music, engine loop, effects
├── ui/
│   ├── hud.py              # speed, minimap, messages
│   └── menus.py            # main menu, pause, settings
└── tests/                  # unit tests for pure logic (no window)
```

## Architecture

- **App shell.** `app.py` owns the Panda3D `ShowBase` instance, the main loop, and a small state machine: `Boot -> Menu -> Playing -> Paused`. Each state has `enter`, `update(dt)`, `exit`, and `handle_event`.
- **Settings.** A JSON file in the user data folder. Values: resolution, display mode, FPS cap, draw distance, traffic density, shadow toggle, master/music/effect volume. Menus write to the same object that the renderer reads.
- **Fixed update vs frame update.** Vehicle physics runs at a fixed step (for example 60 Hz) with collision detection. Rendering and cameras run once per frame. This keeps handling the same at different frame rates.
- **Vehicle.** Use Panda3D Bullet's `BulletVehicle` (raycast vehicle) first, with tuning values (engine force, brake, steering, suspension, wheel friction) in `tuning.py`. Replace with custom logic only if the defaults feel wrong.
- **World streaming.** The city is a grid of chunks. `streaming.py` loads chunks inside a radius of the player and unloads the rest. Load the far ring on a background task so the frame does not stall. Chunks are short data files (road pieces, building placements, lights), not one big model.
- **Procedural fill.** `city_generator.py` places modular buildings and props on a seeded grid so the city can be large without hand-placing every block.
- **Rendering budget.** Frustum culling, distance culling, LOD models (near/mid/far), instancing for props (lamps, trees, signs), texture size limits (for example 512 px for small props), and a cap on dynamic lights and shadow casters.
- **Traffic.** Simple lane-following agents on the road graph, not full Bullet vehicles. Spawn and remove them with the streamed chunks. No pedestrians or police AI in the first build.
- **Camera.** One third-person chase camera with smoothing, plus a hood/first-person toggle later. Keep the code in `camera.py` and let it read vehicle state only.
- **HUD and menus.** Minimal at first: speed, simple map dot, pause menu, settings screen. Use Panda3D's DirectGUI or a small 2D overlay.
- **Audio.** Engine loop controlled by RPM, one music track per station later, plus short effects.

## Milestones

| # | Milestone | Deliverable | Exit check |
| --- | --- | --- | --- |
| M0 | Project setup | `requirements.txt` with pinned Panda3D, panda3d-gltf and Bullet; `main.py` opens an empty window | Starts on target laptop; window closes cleanly |
| M1 | Test scene and render budget | One flat ground, one imported GLB car, one lamp, sky color, FPS counter | Stable frame rate at target resolution; record baseline frame time |
| M2 | Driving | Bullet raycast car with steering, brake, handbrake; follow camera; keyboard input | Car drives on a flat test ground with no physics glitches |
| M3 | One city block | One hand-built chunk: road, sidewalks, a few buildings, lamp posts; one chunk loads and unloads | Frame time stays within budget with the block loaded |
| M4 | Streaming | 3x3 (then 5x5) grid of chunks around the car; background loading; distance culling; LOD switch | No visible stall when crossing a chunk border; memory stays under budget |
| M5 | Procedural city | Grid roads and seeded building placement over many chunks | Drive a large area for 5 minutes without a leak or a crash |
| M6 | Traffic | Lane-following cars on the road graph, spawned near the player | Traffic appears, moves, and is removed behind the player |
| M7 | Game shell | Main menu, pause, settings screen (resolution, display mode, FPS cap, draw distance, volumes) | Every setting takes effect and is saved |
| M8 | Audio and HUD | Engine sound, one music track, speed HUD, map dot | Full loop: menu -> drive -> pause -> quit |

Milestones M1, M2, and M4 are the risky ones. Do them before adding content, because they set the performance limits.

## Performance targets (to be confirmed by measurement)

- Frame time: 16.7 ms (60 FPS) at 1920x1200 on the target laptop. If it fails, lower resolution or draw distance before cutting gameplay.
- System RAM: stay under 2 GB for the game process.
- Draw calls and triangle counts: record a baseline in M1, then treat any 20% rise as a review point.
- Streaming load spike: no main-thread load longer than one frame.

## Testing

- Unit tests (pytest) for pure logic only: settings load/save, chunk math, road network, traffic rules, tuning calculations. No window needed.
- Manual play check at the end of each milestone on the target laptop, with a short note of frame time and memory.
- No test runs the full Panda3D window in CI at first.

## Risks and responses

- **Bullet vehicle feels poor.** Keep the vehicle interface small (`set_inputs`, `step`, `get_state`) so a custom physics body can replace Bullet later.
- **Streaming stalls.** Use background loading with a small budget per frame; build low-detail stand-ins if a chunk is late.
- **Asset licenses.** Keep a `docs/asset-guide/` list of each asset, its source, and its license before it enters `assets/`.
- **Scope creep.** Ship M0-M8 first. Missions, police, pedestrians, and cutscenes come after the first playable build.
