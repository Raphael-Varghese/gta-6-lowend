# GTA 6 Low-End

An independent personal project exploring an open-world, Vice City-inspired 3D driving game built with Python and Panda3D, with performance-conscious design for laptops using integrated graphics.

> **Personal project notice:** This is an independent, unofficial personal project. It is not affiliated with, endorsed by, sponsored by, or connected to Rockstar Games or Take-Two Interactive. Grand Theft Auto and related names are trademarks of their respective owners. This repository does not contain official GTA VI code or assets.

## Project Status

**Version 1.3.0: loading screen and interface redesign**

Version 1.3.0 builds the interface: a full-screen startup loading screen, a redesigned HUD with panels, restyled menus with pill buttons, and a fix that makes every flat UI panel actually draw. It keeps everything from 1.2.0: the distant LOD ring, Graphics detail, six traffic car styles, the GLSL scene shader with classic fallback, the sunset sky, animated cars and people, the city, driving, traffic, pedestrians, delivery runs, radio, audio, menus, and settings. The interface needs no image files, no extra fonts, and no textures.

Loading screen: the game opens on a full-screen loading screen instead of a blank window. It shows the title, version, a pink progress bar with a gold leading edge, the current build stage, a percentage, and a rotating tip. The build runs in seven stages: starting the engine, lighting the city, loading city blocks, building the distant skyline, filling the streets, preparing audio and menus, and ready to drive. The app draws one frame after each stage, so the bar moves with real work. When loading finishes, the screen closes and the main menu appears. Loading took 0.19 seconds at startup on the Linux build machine in a headless probe; a real window adds the frame draws. See [docs/planning/ui-notes.md](docs/planning/ui-notes.md) for the layout, checks, and limits.

Open world view: the detailed world is a 3x3 grid of 100 m chunks around the car, each with road markings, sidewalks, lamp posts, windows, and Bullet colliders. Outside that grid a second, light mesh of every chunk is drawn as far as the Graphics detail setting allows: one box per building, road strips, and a block pad (84 to 120 triangles instead of about 2,400). These far tiles are built on a second background thread, attached two per frame, and removed when the car leaves them. A tile is shown only when its detailed chunk is absent or hidden by draw distance, so there are no holes and no overlap. Panda3D's built-in view-frustum culling skips chunks and tiles that are behind the camera. Bullet colliders belong to loaded near chunks only: sidewalks, buildings, and lamp posts collide while the chunk is loaded and are removed with it, and far tiles are visual only. See [docs/planning/openworld-notes.md](docs/planning/openworld-notes.md) for the numbers, limits, and tests.

Rendering: the Renderer setting has Auto, Shader (GLSL), and Classic (no shader). Auto uses the GLSL 1.20 scene shader on OpenGL 2.1 or newer and fixed-function lights on older drivers. The shader does wrapped sunset sun light, sky-tinted ambient, a soft specular, a pink rim glow, and distance fog that blends into the horizon. If the shader files cannot load, the game drops to classic mode and keeps running. Classic mode uses the same palette with fixed-function ambient and directional lights and built-in fog. The sky is one 288-triangle mesh: a sunset gradient dome, nine cloud streaks, and a two-layer sun disc. It stays the same in both modes. Fog starts at 35% of the draw distance and is full at the far edge of the LOD ring: 400 m on Medium, 600 m on High, and 800 m on Ultra. On Low the ring is off and fog is full at the draw distance itself. See [docs/planning/rendering-notes.md](docs/planning/rendering-notes.md) for the shader values and limits.

Delivery runs: press M while driving to start a run. A yellow ring and a floating beacon show a pickup point on a road nearby. Drive into the ring and a pink dropoff point appears 140 to 320 m away, with a new timer for that leg. Reach the dropoff before the timer runs out to earn cash and get a new dropoff. Each leg pays a base $50, $0.80 per metre, and $2 per second left on the timer. Press M again to cancel a run. The best cash score is saved to `records.json` next to the settings file. Pausing the game freezes the timer, and the reset key keeps the active run. The minimap shows the active target as a yellow or pink dot that stays at the map edge when the target is far away. The pickup ring is 12 m across.

Radio: press N to switch between two generated looping tracks, Vice FM (a soft chord pad) and Neon 84 (a synthwave bass and arpeggio). The radio line on the HUD shows the current station. A short two-tone chime plays at each pickup and dropoff. All five sound files are made in code with sine waves; there are no outside audio assets.

Up to 16 low-poly people walk around the sidewalks of city blocks near the car. Each person walks one way around a block at 0.9 to 1.5 m/s, turns at the corners, and now and then pauses for 1 to 3 seconds. When the player car is close (within 12 m) and moving (over 2 m/s), a person hurries at 1.6 times its walk speed, and a pause ends at once. People spawn on the sidewalk loops of loaded chunks, at 25 to 110 m from the player, at least 1.6 m apart. A person is removed when it is more than 150 m from the player or when its chunk is unloaded. The reset key puts people back around the spawn point. Each person is an articulated figure of 9 colored parts (17 boxes, 204 triangles): torso, head and hair, upper arms and forearms, thighs, shins, and shoes. A procedural walk cycle swings the legs and arms with bent knees and elbows and a leaning, twisting, bobbing torso. A close car changes it to a faster, shorter, bigger hurry stride, and pauses blend into an idle pose with relaxed arms, breathing, and a slow look left and right. The figures are low-poly boxes with jointed poses; they are not GTA 6 level. People have no physics body and do not collide with the car, traffic cars, or each other.

A generated engine loop plays while driving. Its pitch and volume follow the car speed and throttle: a low idle tone at rest, a higher pitch and volume with throttle or speed, and the highest pitch and level at full speed and full throttle. The engine is an effect, so the master and effects volume settings control it. It starts when a drive starts or resumes and stops in pause, settings, and the main menu. The menu click and the delivery chime are effects too. The two radio tracks keep playing from the main menu through driving, pause, and settings, and the music volume setting controls them.

The HUD is drawn on flat panels: a status panel in the top-left corner (title and version, FPS and frame time, chunk and LOD counts, buildings, cell, traffic and pedestrian counts), a delivery and radio panel below it, a speed panel in the bottom-left corner, a controls strip along the bottom between the speed panel and the minimap, and the north-up minimap in the bottom-right corner. The speed is in km/h, and the delivery line shows target, time, cash, and best. The map shows the roads within 130 m of the car, a player dot at the centre with a short nose for the heading, up to 12 traffic cars as yellow dots, up to 16 pedestrians as small cyan dots, and the active delivery target as a larger yellow or pink dot. Panels have a dark blue background, a pink border, and a gold side strip; the left edge follows the window aspect ratio so the panels stay on screen at 4:3, 16:10, and 16:9. The map and the rest of the HUD are hidden behind menus.

The game opens on a main menu after loading: Play, Settings, and Quit over a dark overlay that dims the live scene. Each menu screen has a title, a gold accent rule, a subtitle, pill-shaped action buttons with pink pressed and rollover states, a pink focus band for the keyboard row, and a footer hint line; the main menu also shows a fan-project note. Settings rows show the value in a gold-text pill between two arrow buttons. Earlier versions passed `relief=None` to Panda3D frames, which draws no frame at all, so the dim overlay, minimap panels and dots, focus bands, and button backgrounds were invisible; version 1.3.0 uses flat frames (PGFrameStyle.TFlat) for every colored panel, and the self-test checks this. Esc pauses a drive and freezes the car, traffic, people, world streaming, delivery timer, marker, and engine sound. The pause menu has Resume, Settings, Main Menu, and Quit. The settings screen changes resolution, display mode (windowed, borderless fullscreen, fullscreen), FPS cap (30, 60, 90, 120, 144, or uncapped), draw distance (100 to 300 m), graphics detail (Low, Medium, High, or Ultra, which sets the LOD ring radius and fog distance), renderer (Auto, Shader (GLSL), or Classic (no shader)), and master, music, and effects volume in 10% steps. Each change takes effect at once and is saved to `.gta6lowend/settings.json` in the user folder. A settings file from version 0.7.0 or earlier moves its old fullscreen flag to the new display mode field, and a settings file from 1.0.0 or earlier gets the Auto renderer and Medium graphics detail. Menus work with the mouse and with the keyboard: Up/Down selects, Left/Right changes a setting, Enter or Space chooses, and Esc goes back. The HUD is hidden behind menu screens, and the mouse cursor is shown in menus and hidden while driving.

The city is built from a seed. Each chunk has one city block inside its sidewalks, split into four lots. A per-chunk random number stream seeded from the world seed and the chunk coordinate places one or two buildings on each lot, or leaves a low plaza. Buildings pick a pastel color, window bands on the two facades that face the roads, and a height that falls with distance from the city centre, so tall towers cluster near the origin and lower buildings stand farther out. The same chunk always gets the same buildings, and a different world seed gives a different city. Roads, sidewalks, and twelve lamp posts stay fixed per chunk.

The city streams as 100 m chunks: a 3x3 detailed grid around the car, a background thread that builds chunk meshes ahead of time, at most 4 attached chunks per frame, a near/far mesh switch at 120 m, and distance culling at the draw distance. Chunks that leave the 3x3 grid are removed from the scene and from the Bullet world. The distant LOD ring follows Graphics detail: Low (off), Medium (3-chunk radius, 49 tiles, 40 shown), High (radius 5, 121 tiles, 112 shown), and Ultra (radius 7, 225 tiles, 216 shown), with at most 2 tiles attached per frame and tiles removed when they leave the ring.

Traffic cars follow right-hand lanes on the road grid. Each car drives at 10 to 15 m/s, slows down behind another car in the same lane, and goes straight, right, or left at each junction. No car makes a U-turn. Cars come in six lofted styles (sedan 722 triangles, hatchback 740, van 740, pickup 766, SUV 776, and sports coupe 872) in 12 paint colors, 72 combinations in all. These are procedural low-poly models, not licensed real cars. Each car has a front axle and a rear axle that spin with the distance it travels. Up to 12 cars are active. Cars spawn on loaded road chunks 55 to 130 m from the player, at least 16 m apart. A car is removed when it is more than 190 m from the player or when its road chunk is unloaded. The reset key puts traffic back around the spawn point. Traffic cars are simple lane-following agents with no Bullet physics, so the player car can drive through them for now.

The car uses a Bullet raycast vehicle with four wheels, rear-wheel drive, brakes, a handbrake, and steering that reduces at speed. Sidewalks, building walls, and lamp poles have Bullet collision, so the car climbs the curb, stops at walls, and stops at lamp posts. A follow camera stays behind the car. The player car is a GLB model of 1,146 triangles with four named wheel nodes and vertex colors only (no textures or PBR). Its wheels spin with real speed, its front wheels steer with the steering angle, and its body pitches under acceleration and rolls in turns. The reset key clears all of it. The screen shows the speed in km/h, the FPS counter, the frame time, the loaded chunk counts, the loaded building count, the traffic count, the pedestrian count, the delivery line, the radio line, and the minimap.

Police, traffic collision with the player car, pedestrian collision with cars, more mission types, and traffic or pedestrian sounds are not in the game yet. They are left for later work.

### Controls

| Key | Action |
| --- | --- |
| W or Up arrow | Throttle (drive forward) |
| S or Down arrow | Brake, then reverse when almost stopped |
| A or Left arrow | Steer left |
| D or Right arrow | Steer right |
| Space | Handbrake (locks the rear wheels) |
| R | Reset the car to the spawn point |
| M | Start or cancel a delivery run (while driving) |
| N | Next radio station |
| Esc | Pause the game (in a menu: go back; on the main menu: quit) |

### Menu controls

| Input | Action |
| --- | --- |
| Up / Down arrow | Move the selection |
| Left / Right arrow | Change a setting |
| Enter or Space | Choose the selected button |
| Mouse | Click a button or arrow |
| Esc | Go back one screen; in the pause menu it resumes the game |

## Project Goals

- A large, explorable coastal city inspired by the atmosphere of Vice City.
- A hybrid world built from modular environment assets and procedural systems.
- Dynamically loaded world regions to limit memory and rendering costs.
- Vehicle-focused gameplay, with realistic-feeling driving and vehicle interaction.
- Traffic, pedestrians, and police-response systems, developed incrementally.
- Third-person character and vehicle cameras.
- A configurable HUD, menus, audio, and graphics settings.
- Scalable rendering designed to run on integrated GPUs.

These are development goals, not claims about features that currently exist.

## Planned Technology

| Component | Technology |
| --- | --- |
| Language | Python 3 |
| 3D Engine | Panda3D |
| Model Loading | panda3d-gltf |
| Rendering | OpenGL 2.1+ (GLSL 1.20 shader, with fixed-function fallback) |
| Physics | Panda3D Bullet + custom vehicle logic |
| Models | GLB / glTF |
| Audio | OGG / WAV |
| Shaders | Custom GLSL 1.20 scene shader, optional |
| World | Procedural + modular asset streaming |

## Initial Hardware Target

| Component | Specification |
| --- | --- |
| CPU | Intel Core 3 100U |
| GPU | Intel integrated graphics |
| System RAM | 8 GB |
| Display | 1920 × 1200 |
| Display Modes | Windowed, Borderless Fullscreen, Fullscreen |
| FPS | Configurable, including uncapped |

Performance will be measured on the actual target machine. Resolution, visual quality, world density, and effects will be adjustable. No fixed frame rate is guaranteed at this planning stage.

## Performance Principles

The project will prioritize consistent frame times and predictable memory use over expensive effects. Planned techniques include:

- Frustum and distance culling.
- Level-of-detail models.
- Instancing for repeated scenery.
- Chunk-based world streaming.
- Simplified collision meshes.
- Texture-size limits and mipmaps.
- Limited dynamic lights and shadow casters.
- Optional, scalable post-processing.
- Profiling before adding costly systems.

A large world will need careful asset budgets. A single monolithic city model or unlimited high-resolution textures would be unsuitable for the initial 8 GB RAM target.

## Asset Policy

Models, textures, fonts, and audio will be supplied separately by the project maintainer or obtained from sources whose licenses permit the intended use.

**Do not assume that a model being downloadable from Sketchfab or another asset site makes it free to use.** Check the individual asset's license, attribution requirements, redistribution terms, and commercial-use restrictions before including it.

Large third-party assets will not be committed to this repository by default. Do not upload copyrighted game assets, ripped GTA assets, or files you do not have permission to redistribute.

## Planned Repository Structure

```text
gta-6-lowend/
├── README.md
├── vice_city.py
├── assets/
│   ├── models/
│   ├── textures/
│   ├── audio/
│   └── fonts/
└── docs/
    ├── planning/
    └── asset-guide/
```

## Development Roadmap

1. Planning and asset specification. (done)
2. Project setup: application shell and first release. (done, v0.1.0)
3. Rendering prototype: test scene and render budget. (done, v0.2.0)
4. Vehicle physics and camera systems: driving. (done, v0.3.0)
5. City environment: one hand-built block with collision. (done, v0.4.0)
6. World streaming and LOD: 3x3 streamed chunks. (done, v0.5.0)
7. Procedural city: seeded building placement over many streamed chunks. (done, v0.6.0)
8. City traffic: lane-following cars on the road graph, spawned near the player and removed behind it. (done, v0.7.0)
9. Game shell: main menu, pause, settings, and volume control. (done, v0.8.0)
10. Audio and HUD: engine sound, one music track, speed HUD, and map dot. (done, v0.9.0)
11. Pedestrians and city AI: sidewalk walkers with pauses and reactions to a close car. (done, v0.10.0)
12. Missions and gameplay systems: delivery runs with targets, timer, cash, and a saved best score. (done, v1.0.0)
13. Presentation: two radio stations, world target marker, minimap target, and delivery chime. (done, v1.0.0)
14. Rendering upgrade: GLSL 1.20 scene shader with classic fallback, sunset sky dome, detailed car GLB, lofted traffic with spinning axles, and jointed pedestrian animation. (done, v1.1.0)
15. Open world view: distant LOD ring with distance culling and hand-off, Graphics detail setting, and six traffic car styles. (done, v1.2.0)
16. Interface: startup loading screen, flat-frame fix for all UI panels, restyled menus, and redesigned HUD. (done, v1.3.0)
17. More mission types, police response, collisions for people and traffic, and optimization. (planned)

Each milestone depends on testing the previous one. The complete feature set is not expected to exist in the first playable build.

See [docs/planning/implementation-plan.md](docs/planning/implementation-plan.md) for the code structure and milestone exit checks.

## Running the Project

Requirements: Python 3.12 and the packages in `requirements.txt`.

```bash
pip install -r requirements.txt
python main.py
```

Options:

- `python main.py --version` prints the version.
- `python main.py --self-test` builds the scene without a window, runs rendering checks (renderer choice for 12 setting and OpenGL cases, shader files and their GLSL 120 inputs, the fallback when a shader cannot load, classic fog colour and range, the sky dome, the 1,146-triangle car model and its four wheel nodes, wheel spin and steering, body tilt and reset, six traffic car style meshes with spinning axles, the pedestrian rig and its walk, hurry, and idle pose curves, and the Renderer and Graphics detail rows in the real settings screen), distant LOD checks (light deterministic tiles inside their chunk cell, ring counts for radii 0, 3, and 5, hand-off when chunks enter or leave the near grid, distance-cull fill, and a 10.8 km LOD leak check alongside the chunk leak check), city layout checks (same seed and chunk give the same layout, lots stay inside the block and do not overlap, variety across 9 x 9 chunks), streaming checks (3x3 chunk grid, LOD counts, distance culling, border crossing, a 10.8 km leak check), traffic checks (all six car styles and their two spinning axles, 36 junction paths join the lanes and stay inside the intersection, 12 cars spawn on right-hand lanes 55 to 130 m away and at least 16 m apart, all cars move at least 15 m in 3 simulated seconds without leaving the road or jumping, and a 400 m jump removes the old cars and spawns new ones near the player), driving checks (throttle, brake, handbrake, steering, reset, building collision, lamp collision), shell checks (all four screens and their transitions, window properties for the three display modes, the FPS cap clock mode, every setting changed through the real settings screen and saved to a temporary file, clamping of bad values, migration of old settings files, actual culling at 100 m and 300 m draw distance, audio gains and sound handles, mouse commands, and a paused game loop that does not run), audio and HUD checks (engine idle and full pitch and level targets, pitch and gain rising with speed and throttle, the engine loop starting once and stopping cleanly, volume settings reaching the engine, the engine starting on Play and stopping on pause and Main Menu, the speed readout, the minimap player dot and heading, road grid lines near the car at two positions, traffic and pedestrian dots shown inside 130 m and hidden outside, HUD hiding, and HUD panels hiding and showing with the rest of the HUD), UI checks (the loading state accepts only finish_loading() and then the main menu, the loading screen bar fill, percent, stage, tip rotation, clamping of bad progress, and show/hide, every visible UI frame uses flat relief, menu rows fit between the title rule and the footer, settings labels and values clear the arrows, HUD lines fit their panels with worst-case text, and loading and HUD text widths stay inside their panels), pedestrian checks (sidewalk loop length and corners, 200 samples per block and direction stay on the sidewalk and face along it, 16 people spawn on loaded sidewalks 25 to 110 m away and at least 1.6 m apart, each person has all 9 rig parts and 204 triangles, walking for 3 simulated seconds stays on the sidewalk without jumps, a pause holds the person still and then ends, a close moving car ends a pause and starts a 1.6x hurry, a stopped car does not cause hurry, and a 400 m jump removes the old people and refills the ring), and mission checks (pickup and dropoff targets on roads inside their distance rings, timer countdown and leg time limits, the 12 m pickup radius, cash and best cash, timeout and cancel, 180 road-target samples, the world marker ring and beacon spin and bob, the minimap target dot and its edge clamp, the saved records file with bad-value clamping, and the full flow through the app: M starts and cancels a run, pickup and dropoff play the chime, cash is saved as the best score, N switches the radio station and wraps, pause hides the marker and freezes the timer, and a time out ends the run), quits, and returns exit code 0. The self-test uses a silent audio backend and does not write to your real settings file.
- `python main.py --benchmark` opens the window, starts in the game (no menu), measures frame times for 10 seconds after a 1 second warm-up, saves `benchmark.json` in the user settings folder, prints the result, and quits. Add a number to change the time, for example `--benchmark 30`. Use `--benchmark-out FILE` to save to another file. The result also includes `renderer`, `renderer_requested`, `gl_version`, `graphics_detail`, `lod_radius`, `lod_chunks`, `lod_visible`, `fog_far`, `display_mode`, `draw_distance`, `buildings_loaded`, `traffic_cars`, `pedestrians`, `radio_station`, `traffic_update_max_ms`, and `pedestrians_update_max_ms`.

### Windows executable

Each version has a single-file Windows executable, `GTA6LowEnd.exe`, on the GitHub Releases page. The current version is v1.3.0. The executable is built on a Windows runner by `.github/workflows/release.yml`.

To measure frame time on the target laptop, run `GTA6LowEnd.exe --benchmark` and read `benchmark.json` in `%USERPROFILE%\.gta6lowend\`.

### Building the executable locally (Windows)

```bash
pip install -r requirements-build.txt
pyinstaller --clean --noconfirm GTA6LowEnd.spec
```

The file is written to `dist\GTA6LowEnd.exe`.

## Contributions

This is currently a personal project. Suggestions, bug reports, and constructive feedback are welcome, but please check with the maintainer before contributing or redistributing third-party assets.

## License

This project is released under the MIT License. See the [LICENSE](LICENSE) file for the full terms. Copyright (c) 2026 Code_Boss.

Third-party assets remain subject to their own licenses.
