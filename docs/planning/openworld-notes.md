# Version 1.2 Open World LOD, Graphics Detail, and More Cars Notes

This stage makes the world larger to look at and cheaper to draw at a
distance. It adds a distant LOD ring in the style of the Distant Horizons mod
for Minecraft, a Graphics detail setting, and four more procedural traffic car
styles. It does not add neural/AI rendering or 500 real car models; see
section 5 for why.

## 1. Two-layer open world

The world keeps its seeded 100 m chunk grid inside the 3x3 detailed layer and
adds a second, light layer around it.

| Layer | Who builds it | When it is shown | Colliders |
| --- | --- | --- | --- |
| Near chunk (detailed) | worker thread 1 (`chunk-loader`) | chunk inside the 3x3 grid around the car's chunk; near mesh within 120 m of the car, simple far mesh of the same chunk from 120 m to the draw distance; hidden beyond the draw distance | sidewalks, buildings, lamp posts (Bullet boxes) |
| Distant LOD tile | worker thread 2 (`lod-loader`) | chunk inside the LOD ring and its near chunk is missing or hidden by draw distance | none |

### Near layer (from earlier versions, unchanged rules)

- 9 chunks around the car's chunk, rebuilt within two chunks ahead of time,
  at most 4 attached per frame.
- A chunk leaving the 3x3 grid is removed from the scene and all of its
  Bullet rigid bodies are removed from the Bullet world at once. This is the
  Minecraft-style rule: the loaded area moves with the player, and collision
  only exists where the world is loaded.
- Panda3D's built-in view-frustum culling uses each GeomNode's bounding volume,
  so loaded chunks behind the camera are not drawn.

### Distant LOD ring (Distant Horizons style)

`vice_city/world/lod.py` builds a flat box list for each chunk:

- two full 100 m road strips (12 m wide) at the chunk's west and south edges,
- one paved block pad (81 m square),
- one plain box per building or plaza using the same seeded layout and palette
  as the detailed chunk.

No sidewalks, road markings, lamp posts, roof caps, windows, or colliders.
Each tile is **7 to 10 boxes, 84 to 120 triangles** (average 99.8), one mesh
and one draw call. A detailed near mesh in the same area is about 2,400
triangles (a tested chunk was 2,388), so a tile is roughly 1/20 of the near
geometry and cannot be told apart at a few hundred metres.

Streaming rules:

- The ring is a square of `lod_radius` chunks around the car's chunk. Tiles are
  requested from the `lod-loader` thread, attached nearest first at most
  **2 per frame**, and removed (node freed) when they leave the ring.
- A LOD tile is shown **only when its detailed chunk is missing or hidden by
  distance culling**, and is hidden while that detailed chunk is visible.
  Results: no holes at the edge of the near grid, no holes when a low draw
  distance culls a near chunk, and no overlap between detailed and LOD
  geometry.
- When a car crosses into a new chunk, the chunk that leaves the 3x3 grid is
  already covered by its LOD tile (the ring is wider than the near grid), so
  there is no pop to empty ground. The tile under the car is hidden at once
  when the detailed chunk attaches.
- LOD tiles receive the scene shader or classic lights and fog like any other
  mesh under `render`. They sit in normal opaque bins, so Panda3D's built-in
  view-frustum culling skips tiles behind the camera.
- LOD tiles have no Bullet bodies. A check on the live streaming world shows
  the Bullet world holds exactly the near collider count (193 bodies for 193
  near colliders) with a 225-tile Ultra ring attached.

### Graphics detail levels

New `graphics_detail` setting: **Low, Medium (default), High, Ultra**. It
controls the LOD ring radius and the fog distance only; the Renderer setting
still picks the shader or classic mode.

| Level | LOD radius (chunks) | Tiles attached | Tiles shown (over 9 near chunks) | Extra draw calls | Extra triangles (shown) | Fog full at | Fog starts at (draw 200 m) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Low | 0 (off) | 0 | 0 | 0 | 0 | draw distance (100 to 300 m) | 70 m |
| Medium | 3 | 49 (7x7) | 40 | 40 | about 4,000 | 400 m | 70 m |
| High | 5 | 121 (11x11) | 112 | 112 | about 11,200 | 600 m | 70 m |
| Ultra | 7 | 225 (15x15) | 216 | 216 | about 21,600 | 800 m | 70 m |

Fog rule (`fog_range_for(draw_distance, lod_distance)` in
`vice_city/render/lighting.py`): start at 35% of the draw distance, full at
`max(draw distance, LOD ring far edge)` where the ring far edge is
`(radius + 1) * 100 m` (0 when the ring is off). Examples: draw 200 + Low gives
(70, 200), the 1.1.0 look; draw 200 + Medium gives (70, 400); draw 100 + High
gives (35, 600); draw 300 + Ultra gives (105, 800). The same numbers feed the
shader's `fog_near` / `fog_far` inputs and the classic `Fog` node, and the
pink horizon band of the sky matches the fog colour, so far tiles fade into
the horizon in both renderer modes.

The ring can be switched at runtime from the settings menu. Tiles outside the
new radius unload at once; new tiles fill in over the next frames.

### Measured costs (Linux VM, CPython 3.12, no display)

| Measurement | Result |
| --- | --- |
| One tile: `lod_boxes` | 0.097 ms average, 0.171 ms max |
| One tile: `make_boxes` (mesh build) | 0.31 ms average, 0.57 ms max |
| Preload from spawn, radius 3 (near 9 chunks + 49 tiles, 2 attachments per update, 2 ms sleeps) | 177 ms |
| Radius 5 after that | 100 ms (121 tiles) |
| Radius 7 after that | 155 ms (225 tiles) |
| Radius 0 (off) | 1.6 ms |
| Steady `streaming.update` with a 225-tile Ultra ring, not moving | 0.27 ms average, 2.48 ms max |
| Game loop `_update` with Medium ring while driving (headless, no drawing) | 0.94 ms average, 4.74 ms max over 150 frames |

Startup blocks once for `preload_lod` (about 0.2 s for Medium, 0.3 s for
Ultra) so the first frame already has the horizon filled. After that, builds
happen on the worker thread.

Draw-call cost is the main trade-off: each shown tile is one draw call (40, 112,
or 216 extra). The geometry is very small; the cost on integrated graphics is
the per-draw-call CPU work. That is why Low and Medium exist and why Medium is
the default.

## 2. Car models

Traffic now has **six lofted body styles** built by `vice_city/render/vehicle_mesh.py`:

| Style | Triangles | Length | Height | Wheel radius | Notes |
| --- | --- | --- | --- | --- | --- |
| sedan | 722 | 4.6 m | 1.40 m | 0.32 m | three-box body, from 1.1.0 |
| hatchback | 740 | 4.0 m | 1.42 m | 0.30 m | tall cabin, long roof, hatch glass, roof spoiler |
| van | 740 | 5.0 m | 2.00 m | 0.34 m | tall box, from 1.1.0 |
| pickup | 766 | 5.4 m | 1.74 m | 0.38 m | cab plus open cargo bed with walls and tailgate |
| suv | 776 | 4.8 m | 1.87 m | 0.37 m | long roof with rails, tall tailgate glass, lower cladding |
| sports | 872 | 4.5 m | 1.22 m | 0.33 m | low wide coupe, fastback glass, rear wing, splitter, side intakes |

`vice_city/traffic/spawner.py` now lists **12 paint colours** (white, blue,
yellow, green, orange, purple, red, teal, silver, black, sky blue, burgundy),
so the traffic system picks from **6 x 12 = 72 combinations**. Every style has
its own wheel radius, track, and axle offsets (`TRAFFIC_SPECS`), and keeps the
two spinning axle nodes from 1.1.0. In the self-test, 12 spawned cars showed
all six styles.

**Not done: 500 real car models.** 500 detailed real car models are not in
this build and will not be added in this form:

- Real cars are licensed designs. Copying them raises copyright and trademark
  issues; this project only ships its own procedural geometry.
- 500 detailed models mean hundreds of thousands of triangles and a very large
  download. The target is integrated graphics and 8 GB RAM, and the game is a
  single-file EXE built in under a minute.
- This project has no artists or model pipeline for that; each style here is a
  few hundred triangles of code-generated loft and boxes.

The six styles give traffic real variety at almost no cost. More styles can
be added the same way in `vehicle_mesh.py` if wanted.

## 3. Open-world physics (Minecraft-style streaming rules)

What is in place, with the Minecraft Java inspiration in brackets:

- **Chunk-based loaded area** [player-centred loaded chunks]: 9 chunks around
  the car, streamed in and out as the car drives.
- **Collision follows the chunks** [blocks only collide while loaded]: each
  loaded chunk attaches Bullet box bodies for its 4 sidewalks, each building
  (wall plus roof height), and each lamp pole (12 per chunk); leaving the 3x3
  grid removes every one of those bodies. The car is a Bullet raycast vehicle,
  so it climbs curbs, stops at walls, and stops at lamp posts only inside the
  loaded area.
- **Seeded procedural world** [world seed]: the same seed and chunk always
  give the same buildings, plazas, and now LOD tiles.
- **No collision for the far layer**: distant LOD tiles are visual only. The
  car can never reach a tile without its detailed chunk loading first, because
  the detailed grid moves with the car.
- Pedestrians and traffic cars are still lane/sidewalk agents without Bullet
  bodies, so the player car drives through them. This was not changed.

## 4. Graphics detail in the menu

The Settings screen has a new **Graphics detail** row between Draw distance
and Renderer. It uses the same arrow buttons and Left/Right keys as the other
settings (a stepped choice: Low, Medium, High, Ultra). Each click changes the
LOD ring radius and the fog distance at once, and saves the value to
`settings.json`. The settings file now has 10 fields; a file from 1.0.0 or
older gets `graphics_detail: medium` by default. The row layout was tightened
(row spacing 0.115 instead of 0.125) to fit the tenth row above the footer.

## 5. Not added

- **AI / neural rendering for realism**: not added. This machine has no GPU,
  and the target is integrated graphics with 8 GB RAM. Neural rendering,
  learned upscaling, or diffusion passes need large model files, extra
  dependencies, and GPU time per frame that this target cannot pay. The
  graphics side stays with the GLSL 1.20 shader, the sunset sky, vertex
  colours, and the LOD ring. The request said "only if possible"; it is not
  possible here without breaking the low-end goal.
- **500 real car models**: see section 2. Six procedural styles and 12 colours
  are in this build.
- Police, traffic/pedestrian collisions, new mission types, and new sounds
  stay on the roadmap.

## 6. Checks (Linux, no display)

| Check | Result |
| --- | --- |
| `python -m compileall -q vice_city tools main.py` | passed |
| `python main.py --self-test` | exit 0, about 6.6 s |
| `python main.py --version` | `GTA 6 Low-End 1.2.0` |
| Render checks | as in 1.1.0, plus fog helper cases: (200, None) = (70, 200), (100, 300) = (35, 300), (200, 400) = (70, 400), (60, None) = (25, 60); default Medium gives LOD distance 400 and classic fog (70, 400); shader mode fog (105, 500) for draw 300 + LOD 500; restoring returns to (70, 400). All six traffic styles: triangle counts 722 / 740 / 740 / 766 / 776 / 872, boundaries on the ground (z low 0.01 to 0.02, high 1.22 to 2.00), two axles each, wheel spin and axle pitch match. |
| Distant LOD checks | tile for chunk (2, -3) is deterministic, differs from chunk (7, 4), has 9 boxes (3 base + 6 lots = 108 triangles) against 2,388 near triangles; every box is inside its chunk cell (roads may reach 6 m over the edge) and above ground; default ring radius 3: 49 tiles, 40 shown, 9 hidden, near collider count unchanged, every shown tile outside the near grid, every near-grid tile hidden, triangle count matches; radius 0 removes all tiles and keeps 9 near chunks; radius 5: 121 tiles, 112 shown, 9 hidden; moving 300 m: ring becomes the 11x11 square around chunk (0, 3), old tile (0, -3) removed, chunk (0, 1) leaving the near grid shows its LOD tile again, chunk (0, 3) entering the near grid hides its LOD tile; at the chunk corner (0, 300) the culled near chunk (1, 4) shows its LOD tile: 113 shown, 8 hidden, 1 culled; default state restored afterwards |
| Long drive with LOD | 10.8 km, 2,160 updates: near chunks stay at 9, LOD tiles peak at 49 and end at 49 (the exact 7x7 ring around the final chunk), no LOD tile leak, LOD pending stays at or below 7, 40 shown and 9 hidden at the end |
| Streaming checks | unchanged and passing (preload, LOD counts 5 near / 4 far / 0 culled and 4 / 4 / 1, border crossings with no short frames, 3x3 chunks and collider count after the 150 m run) |
| Traffic checks | 36 junction paths; 12 cars spawn; all six styles seen in 12 cars; 2 axles each; wheel spin and axle pitch match; 400 m jump removes old cars and respawns; movement at least 15 m in 3 s; max update 2.45 ms |
| Shell settings checks | 10 fields round-trip in the saved file (sample uses High detail); bad value `"weird"` becomes Medium; old 0.7.0 file gets Medium; Graphics detail row: Medium (radius 3, fog far 400) → High (radius 5, fog far 600, classic Fog opaque point 600) → Ultra (radius 7, fog far 800) → Low (radius 0, 0 tiles after an update, fog far 200) → Medium (radius 3, fog far 400, 49 tiles preloaded); every step saved to the temporary file; 9 choice rows checked |
| Live headless probe | 150 forced 1/60 s frames with full throttle and shader mode forced: car reached 40.9 km/h in chunk (0, -1); 49 LOD tiles attached, 41 shown, 8 hidden, 1 near chunk culled; update 0.94 ms average, 4.74 ms max (no drawing); both a shown LOD tile and a near chunk report the scene shader; switching detail High → Ultra → Low → Medium changed radius, fog far, and tiles as expected; settings file saved Medium |
| Bullet world check with 225-tile Ultra ring | 193 rigid bodies in the Bullet world, 193 near colliders; LOD tiles add none |

## 7. Not checked

- No visual look check: nobody has seen the far skyline, the fog blend, the
  hand-off between a detailed chunk and its LOD tile, the new car shapes, or
  the new settings row on screen.
- No real GPU compile or draw for the shader (same as 1.1.0), and no frame
  time or memory measurement on the target laptop. Draw-call counts rose with
  Graphics detail (40 / 112 / 216 extra draws for Medium / High / Ultra).
  Run `GTA6LowEnd.exe --benchmark 30` once per Graphics detail level and
  compare `avg_fps`, `avg_frame_ms`, `max_frame_ms`, `lod_chunks`,
  `lod_visible`, and `fog_far` in `benchmark.json`.
- View-frustum culling is Panda3D's built-in culling using mesh bounds (LOD
  tile bounds are present, for example radius 82.7 m for one tile); it was not
  observed in a window.
- Not measured: memory use of the LOD ring on the target laptop. The heaviest
  ring is 225 tiny one-GEOM nodes (about 22,000 triangles before culling).

## Windows build check (GitHub Actions, v1.2.0)

Run [51635646013](https://github.com/Raphael-Varghese/gta-6-lowend/actions/runs/51635646013),
commit `6478e77`, on `windows-latest` with Python 3.12 and Panda3D 1.10.16. All
steps passed; the job ran from 17:35:19 to 17:37:02 UTC (1 min 43 s).

| Step | Time (UTC) | Duration | Result |
| --- | --- | --- | --- |
| Self-test with Python (no window) | 17:35:47 – 17:35:55 | 8 s | passed |
| Build EXE (`pyinstaller --clean --noconfirm GTA6LowEnd.spec`) | 17:35:55 – 17:36:40 | 45 s | passed |
| Smoke test EXE (`GTA6LowEnd.exe --self-test`) | 17:36:40 – 17:36:51 | 11 s | passed, exit 0 |
| Create GitHub Release | 17:36:51 – 17:36:58 | 7 s | passed |

- Release: <https://github.com/Raphael-Varghese/gta-6-lowend/releases/tag/v1.2.0>,
  name "v1.2.0 - Release 1.2: Open World LOD, Graphics Detail, and More Cars",
  tag `v1.2.0` on commit `6478e77`, draft false, prerelease false.
- Asset `GTA6LowEnd.exe` is attached to the release and is rebuilt on every
  push to `main` (documentation commits too), so its byte size and SHA-256
  change a little between rebuilds. First passing build (run 51635646013):
  64,387,287 bytes, SHA-256
  `9b4d23528a5e4e8e4ef44770f71db97048da3350b1f8a9892f772bbd7c054dba`; a range
  request on the download URL answered HTTP 206 with `bytes 0-99/64387287`.
- What the EXE smoke test proves: the frozen single-file EXE runs the full
  self-test, including the new LOD checks (49-tile ring, hand-off, distance
  cull fill) and the 10.8 km drive with the LOD ring, in 11 s. No Python
  modules or data files are missing from the package.

### Still not verified after the Windows run

- No real GPU compile or draw, and no visual look check: both Windows runs
  were windowless. The far skyline, the fog blend, the LOD hand-off, the new
  car bodies, and the enlarged settings screen have not been seen on screen.
- No frame-time or memory measurement on the target laptop. Draw calls rise
  with Graphics detail (40, 112, or 216 extra tiles). Next checks on a real
  machine: run `GTA6LowEnd.exe --benchmark 30` once for Low, Medium, High, and
  Ultra, and compare `avg_fps`, `avg_frame_ms`, `max_frame_ms`, `lod_chunks`,
  `lod_visible`, and `fog_far` in `benchmark.json`. If Ultra is too slow on
  integrated graphics, use Medium (default) or Low.
- AI/neural rendering is not in the build, and 500 real car models are not in
  the build (see sections 2 and 5).
