# Version 1.1 Rendering, Models, and Animation Notes

This stage focuses on rendering, GPU work, models, and animation. It does not
add police, collisions, or missions; those stay on the roadmap for later work.
The world still needs no PBR renderer, no textures, and no normal maps: every
model is drawn with vertex colours, so the game runs on drivers back to
OpenGL 2.1 and on fixed-function hardware.

## 1. Renderer modes and fallback

The Settings screen has a new **Renderer** row with three choices:

| Setting | What it does |
| --- | --- |
| Auto (default) | Uses the GLSL scene shader when the OpenGL version is 2.1 or newer. Uses classic fixed-function lighting on older drivers, and when there is no window (self-test). |
| Shader (GLSL) | Requests `vice_city/render/shaders/tint.vert.glsl` and `tint.frag.glsl`. Falls back to classic if the driver is older than OpenGL 2.1 or the shader files cannot load. |
| Classic (no shader) | Uses Panda3D's fixed-function pipeline: vertex colours, one ambient light, one directional sun light, and built-in linear fog. No shader at all. |

- `renderer_mode_for(requested, gl_major, gl_minor)` is a pure function and is
  checked for OpenGL 1.4, 2.0, 2.1, 3.3, 4.6, and an unknown/headless version.
- `SceneRenderer` applies the mode to the `render` root: shader inputs and
  shader on the root, or classic fog on the root. The sky dome turns the
  shader and fog off on itself, so it never uses either.
- OpenGL 2.1 is the floor for the shader because it guarantees GLSL 1.20.
  The shader files start with `#version 120`. They do not sample textures and
  do not use `p3d_Material`, `p3d_LightSource`, PBR inputs, or normal maps.
- If a shader cannot load, `SceneRenderer` catches the error, records
  `fallback_reason`, and uses classic mode with lights and fog. This path is
  covered by a check with a deliberately failing loader.
- The PyInstaller spec copies `vice_city/render/shaders` into the EXE. The
  Windows EXE self-test runs the shader file checks, so a missing shader
  folder breaks the build check before release. Even then the fallback would
  keep the game playable.

### Shader inputs and values

Shader (GLSL 1.20):

| Input | Value |
| --- | --- |
| Vertex colour | `p3d_Color * p3d_ColorScale` (RGBA per vertex). GLB and runtime meshes both carry a `color` column. |
| `sun_dir` | `(-0.45, 0.55, 0.24)` normalised (points toward the sun, about 19 degrees above the horizon) |
| `sun_color` | `(0.95, 0.72, 0.52)` warm sunset |
| `ambient_color` | `(0.42, 0.40, 0.56)` cool purple |
| `rim_color` | `(1.0, 0.56, 0.64)` pink rim glow |
| `fog_color` | `(1.0, 0.64, 0.46)` same as the horizon band of the sky |
| `spec_strength` | `0.30` |
| `fog_near`, `fog_far` | 35% of draw distance and the draw distance itself (fog range) |
| `camera_pos` | Camera position in world space, updated once per frame |

The fragment shader does wrapped Lambert sun light (`clamp((ndl + 0.25) / 1.25, 0, 1)`),
sky-tinted ambient from the normal's up amount, a power-42 specular highlight,
a rim term, and smoothstep distance fog into the fog colour. Colours are
clamped to 0..1.

Classic mode uses the same palette: ambient `(0.50, 0.46, 0.60)`, directional
sun `(1.0, 0.80, 0.62)` shining away from the sun direction, and a Panda `Fog`
with the fog colour and the same near/far range. Changing draw distance in the
settings screen updates the fog range at once in both modes.

## 2. Sky and lighting

- `vice_city/render/sky.py` builds one unlit, unfogged, unshaded mesh of
  **288 triangles**: a 216-triangle gradient dome (five bands from below the
  horizon to the zenith, 24 segments), nine cloud streaks (36 triangles), and
  two sun discs (halo plus core, 36 triangles).
- Dome radius is 3000 m, with the horizon ring 30 m below the camera.
- The sky is drawn in the `background` bin with depth test and depth write
  off, so it sits behind the city. The window background colour is the horizon
  colour, so nothing changes if the dome is ever skipped.
- Lights are attached to `render` for classic mode. `ground` is now one
  12-triangle box (top face 2 cm below the road) with vertex colours and
  normals, so it works in both modes and with fog.

## 3. Models

### Player car (`assets/models/car.glb`)

- **81,720 bytes, 1,146 triangles** (was 46,376 bytes, 656 triangles).
  - Body mesh: 506 triangles. Eight-point cross-section rings are lofted along
    the car to make a sloped nose, hood, cowl, rear deck, and tail. On top sit
    a glass canopy with a painted roof, roof rails, a front splitter, grille,
    side skirts, rear diffuser, slim headlights and daytime lights, hood vents,
    mirrors, exhaust tips, a full-width taillight bar with bright end blocks, a
    plate, and a rear wing on two supports with end plates.
  - Four wheels: 160 triangles each (tire, dark rim disc, five light spokes on
    both faces, hub cap).
- Nodes: `PlayerCar` → `Body`, `Wheel_FL`, `Wheel_FR`, `Wheel_RL`, `Wheel_RR`.
  Each wheel node sits at its hub centre: x = ±0.86 m, y = ±1.38 m, z = 0.36 m
  (the tuning wheel radius), so rotating a wheel node spins it in place.
- Every vertex carries position, normal, and RGBA colour. There is one white
  material and no texture, UV, or PBR texture input. Vertex colours drive both
  the shader and classic mode.
- `tools/make_car_glb.py` generates the file from
  `vice_city/render/vehicle_mesh.py` (pure Python triangle data). Two runs give
  the same bytes: SHA-256 `13b063e97f3ea5ec133c89a65d332c0d5f67d924d59be8f8b99bbeb9a084073a`.

### Traffic cars (built at run time)

- Two body styles, both from `vehicle_mesh.py` and `render/models.py`:
  **sedan: 722 triangles**, **van: 740 triangles**. Eight paint colours.
- Each car has three meshes: body, front axle (both front wheels), rear axle
  (both rear wheels). An axle sits at hub height and spins around X, so
  spinning four wheels costs two nodes instead of four. Wheel spin angle is
  minus the driven distance divided by the wheel radius.
- Sedan wheel radius 0.32 m at ±1.35 m along the body; van wheel radius
  0.34 m at ±1.55 m. Vans add side glass and a rear window; sedans have a
  rounded three-box loft.
- Traffic cars share the same vertex-colour shader and classic lights as the
  city and the player car.

## 4. Animation

### Player car (`vice_city/render/car_visual.py`)

- Wheels spin with real speed: 20 m/s at radius 0.36 m gives 318.3 degrees per
  0.1 s. Forward driving is negative pitch on the wheel nodes.
- Front wheels steer with the real Bullet steering angle (right turn =
  negative heading); rear wheels do not steer.
- The body shell sits on a pivot 0.45 m above the ground. It pitches with
  acceleration (up to ±2.6 degrees, nose up while accelerating) and rolls with
  steering and the square of speed (up to ±4.5 degrees, leaning out of turns).
  Both are smoothed at 6 per second.
- Reset clears spin, steering, pitch, and roll. The model code finds nodes by
  name and does nothing when a model has no such nodes.

### Pedestrians (`vice_city/pedestrians/rig.py`, `anim.py`)

- Each person is now an articulated figure: **9 mesh parts, 17 boxes,
  204 triangles** (was one mesh of 7 boxes, 84 triangles). Part pivots:
  torso at the waist (pelvis, chest, neck, head, hair), shoulders → elbows
  with forearms and hands, hips → knees with thighs, shins, and shoes.
  Heights: hips 0.95 m, shoulder 1.45 m, about 1.87 m tall at scale 1;
  people are scaled 0.90 to 0.99 for variety.
- Pose curves (`anim.py`) are pure functions checked without a scene graph:
  - Walk: thighs swing ±23 to ±41 degrees (effort 0 to 1), knees bend up to
    36 to 62 degrees only while that leg swings forward, arms swing opposite
    to the same-side leg with bent elbows, torso leans forward 3.5 to 11
    degrees, twists, rolls, and bobs 0.020 to 0.040 m.
  - Hurry: effort rises toward 1.0, the stride shortens from 1.42 m to 1.02 m
    per cycle, so the cadence rises, and the swing, lean, and elbow bend grow.
    Measured in the self-test: thigh swing range 58.6 degrees, knee 45.1,
    arm 46.6, torso bob 0.027 m over 3 simulated seconds of walking.
  - Idle: nearly straight legs, relaxed arms, slow breathing bob, and a slow
    look left and right with the torso (3.83 degrees of sway measured over
    2.4 seconds). Walking and idle poses blend at 5 per second, so a stop
    settles into the idle pose within about 0.2 s.
- Pausing freezes position and blends to idle; a close moving car still ends
  the pause and starts the hurry at once, with a faster stride.

## 5. Draw-call and geometry budget note

The rendering upgrade adds geometry, which is still small, and split meshes,
which raise draw calls:

| Item | Before 1.1.0 | In 1.1.0 |
| --- | --- | --- |
| Player car | 656 triangles, 1 mesh | 1,146 triangles, 5 meshes (body + 4 wheels) |
| Traffic, 12 cars | 132 triangles, 1 mesh each | 722/740 triangles, 3 meshes each (body + 2 axles) |
| Pedestrians, 16 people | 84 triangles, 1 mesh each | 204 triangles, 9 meshes each |
| Sky | none | 288 triangles, 1 mesh |
| Ground | 2 triangles, 1 card | 12 triangles, 1 mesh |

Triangles stay low (about 3,300 for 16 people plus 8,800 for 12 traffic cars
plus 1,146 for the player car, before city chunks). The extra meshes mean more
draw calls: about 144 for people and 36 for traffic, before chunks and the
player car. That is the main thing to measure on the target laptop with
`GTA6LowEnd.exe --benchmark 30` using Renderer Auto and Renderer Classic. If
draw calls hurt frame time, the next step is batching or fewer parts per
person, not more geometry.

## 6. Checks (Linux, no display)

| Check | Result |
| --- | --- |
| `python -m compileall -q vice_city tools main.py` | passed |
| `python main.py --self-test` | exit 0, about 6.6 s |
| `python main.py --version` | `GTA 6 Low-End 1.1.0` |
| `python tools/make_car_glb.py` twice | same 81,720 bytes and same SHA-256 both times |
| Khronos `glslangValidator` 16.7.0: `-S vert`, `-S frag`, and link | exit 0 for all three (GLSL 120 syntax, compile, and link check) |
| Render checks | renderer choice for 12 setting/version cases; shader files contain GLSL 120 and the needed inputs; no texture/material/light-source tokens; missing shader file raises; failing shader loader falls back to classic with fog; headless Auto is classic with fog colour and fog range from draw distance; forced shader mode covers scene meshes but not the sky and turns fixed-function fog off; all 9 shader inputs are set; restoring classic brings fog back; sky has 288 triangles and no shader; sun sits low (z between 100 and 500 at 1000 m); car has 1,146 triangles, 4 wheel nodes at their hub centres on the ground, body pivot; wheel spin and steering values and node HPR; body pitch > 0 and roll < 0 on an accelerating right turn; zero dt is safe; reset clears the pose; sedan 722 and van 740 triangles with 2 axles, bounds on the ground, and axle pitch equal to wheel spin |
| Traffic checks | 36 junction paths; 12 cars spawn on right-hand lanes; driving checks unchanged; both styles present; every car has 2 axles; a 0.5 s advance turns the wheels by `-degrees(speed * 0.5 / radius)` and the axle nodes follow |
| Pedestrian checks | pose curve checks (phase 0, heel strike, opposite arm/leg swing, hurry > calm, bounds, idle sway, blend ends, stride, phase advance); every person has all 9 rig parts; walking ranges thigh 58.6, knee 45.1, arm 46.6 degrees and torso bob 0.027 m; idle sway 3.83 degrees with calm legs and a settled blend; existing spawn, walk, pause, hurry, and respawn checks unchanged; 16/16 pedestrians moved at least 1 m in 3 s |
| Settings checks | 9 settings fields round-trip in the settings file; bad `renderer` value becomes `auto`; old 0.7.0 file gets `renderer: auto`; Renderer row goes Auto → Shader (GLSL) → Classic (no shader) → Auto through the real settings screen, saves each value, applies the shader to the scene, keeps the shader off the sky, clears fog in shader mode, and restores fog in classic mode; 8 choice rows checked |
| Headless drive-loop probe (stub camera, 60 frames, throttle + right steer, forced shader mode) | 71.7 km/h; wheel FL HPR (-13.18, 232.89, 0), rear RR HPR (0, 232.89, 0); body pitch 0.399 and roll -0.919 degrees; `camera_pos` shader input equals the live camera position (1.89, 24.18, 4.02); first traffic axle pitch 0 → 121.39 degrees; pedestrian thigh/shin/arm angles kept changing; 9 geometry nodes per person; M started a delivery and updated the HUD, N switched radio, Esc paused and hid the HUD and marker, Esc resumed; renderer back to Auto restored classic fog; reset cleared the car animation; game-loop update (no rendering) averaged 2.26 ms per frame, max 17.93 ms |

## 7. Not checked

- The GLSL shaders have not been compiled or drawn by a real GPU driver.
  This build machine has no display and no OpenGL libraries. `glslangValidator`
  proves the GLSL 120 syntax, compile, and link, not Panda3D's runtime shader
  generation on Intel, AMD, or NVIDIA drivers. The first check on a real
  machine: run the game, look at the scene in Auto (Shader), compare with
  Renderer → Classic (no shader); if anything looks wrong, switch to Classic.
- No screenshot or visual look check was done: sky bands, sun disc, cloud
  streaks, car shape, pedestrian proportions, body tilt, and wheel positions
  are unchecked by eye.
- Nothing was heard (audio unchanged).
- Frame time and memory on the target laptop were not measured. Run
  `GTA6LowEnd.exe --benchmark 30` in Auto and again in Classic, and record the
  numbers below.
- The benchmark JSON now includes `renderer`, `renderer_requested`,
  `gl_version`, and the earlier fields.

## Windows build check (GitHub Actions, v1.1.0)

Run [51630106058](https://github.com/Raphael-Varghese/gta-6-lowend/actions/runs/51630106058),
commit `410227d`, on `windows-latest` with Python 3.12 and Panda3D 1.10.16. All
steps passed; the job ran from 17:00:52 to 17:02:47 UTC (1 min 55 s). The
follow-up documentation commit `47bb909` rebuilt and checked the release again
in run [51630715620](https://github.com/Raphael-Varghese/gta-6-lowend/actions/runs/51630715620);
all steps passed there too (job 17:04:36 to 17:06:18 UTC), with 7 s for the
Python self-test, 47 s for the EXE build, and 11 s for the EXE smoke test.

| Step | Time (UTC) | Duration | Result |
| --- | --- | --- | --- |
| Self-test with Python (no window) | 17:01:29 – 17:01:37 | 8 s | passed |
| Build EXE (`pyinstaller --clean --noconfirm GTA6LowEnd.spec`) | 17:01:37 – 17:02:25 | 48 s | passed |
| Smoke test EXE (`GTA6LowEnd.exe --self-test`) | 17:02:25 – 17:02:36 | 11 s | passed, exit 0 |
| Create GitHub Release | 17:02:36 – 17:02:44 | 8 s | passed |

- Release: <https://github.com/Raphael-Varghese/gta-6-lowend/releases/tag/v1.1.0>,
  name "v1.1.0 - Release 1.1: Shaders, Models, and Animation", tag `v1.1.0` on
  commit `410227d`, draft false, prerelease false.
- Asset `GTA6LowEnd.exe` is attached to the release. The workflow rebuilds it on
  every push to `main` (documentation commits too), so its byte size and
  SHA-256 change a little between rebuilds. Known builds: 64,372,157 bytes,
  SHA-256 `0b6039c56d3dad0b899df8f4747412264ec091470961c6ea137c6f635ec96b56`
  (run 51630106058) and 64,372,395 bytes, SHA-256
  `ba771885dc2f0338ae665f810d2379b6e1ce930ab6d88f02ca438afd76edc57b`
  (run 51630715620). A range request on the download URL answered HTTP 206 with
  `bytes 0-99/64372395`.
- What the EXE smoke test proves: the shaders are inside the single-file EXE,
  the frozen app finds them through `sys._MEIPASS` and
  `Filename.fromOsSpecific`, and Panda3D loads the GLSL text as a shader on
  Windows without a window. It does not prove that a GPU driver compiles the
  shader; that is the first thing to check in a real window on the target
  laptop.

### First Windows build failure and fix

The first run for 1.1.0 (51629302725, commit `14903ac`) failed in the Python
self-test step. Logs needed admin access, so the workflow self-test and EXE
smoke-test steps now print the last 30 lines of output as a check annotation
when they fail. The annotation showed:

```text
:shader(error): Could not find shader file: D:\a\gta-6-lowend\...\tint.vert.glsl
AttributeError: 'NoneType' object has no attribute 'getErrorFlag'
```

Panda3D's `Shader.load` did not accept the raw Windows drive path string and
returned `None` instead of raising. Fix in `vice_city/render/lighting.py`:
`load_scene_shader` now passes `Filename.fromOsSpecific(str(path.resolve()))`
for both files, and raises `RuntimeError` when `Shader.load` returns `None`
or the shader has its error flag set. `SceneRenderer` catches that error and
falls back to classic mode. Linux self-test still passes after the fix, and
the Windows run above passed all steps.

### Still not verified after the Windows run

- No real GPU compile or draw: both Windows runs were windowless. GLSL 120
  compile on Intel, AMD, or NVIDIA drivers, the look of the shader, the sky,
  the car, the people, and the animations in a window are all unchecked.
- No frame-time or memory measurement on the target laptop.
- Next checks on a real machine: run `GTA6LowEnd.exe`, look at Auto (Shader)
  and Classic (no shader), then run `GTA6LowEnd.exe --benchmark 30` in both
  modes and compare `avg_fps`, `avg_frame_ms`, `median_frame_ms`,
  `max_frame_ms`, and `renderer` in `benchmark.json`.
