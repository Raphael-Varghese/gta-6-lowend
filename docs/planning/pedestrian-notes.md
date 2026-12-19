# Stage 10 Pedestrians and City AI Notes

Stage 10 adds walking pedestrians on the city sidewalks, plus the sidewalk path, walking AI, spawn/remove logic, a pedestrian count on the HUD, and pedestrian dots on the minimap. Code: `vice_city/pedestrians/sidewalk.py` (pure sidewalk loop geometry), `vice_city/pedestrians/walker.py` (one person's state and AI), `vice_city/pedestrians/system.py` (mesh builder, spawning, removal, stats), and wiring in `vice_city/app.py`, `vice_city/render/hud.py`, and `vice_city/render/minimap.py`.

## Sidewalk loops

Each chunk block has a sidewalk strip around its interior, between 6 m (`ROAD_HALF_WIDTH`) and 9.5 m (`BLOCK_MARGIN`) from the block edges. People walk on the centre line of that strip: a rectangle with corners at 7.75 m (`PATH_INSET`) and 92.25 m from the block origin.

- One side is 84.5 m (`SIDE_LENGTH`). The loop is 4 x 84.5 = 338 m long.
- Loop order: from the south-west corner north (+Y), then east (+X), then south (-Y), then west (-X). Distance `s` wraps around at 338 m.
- Heading comes from two probes 0.5 m on each side of `s`, so it blends through 45 degrees near a corner instead of snapping by 90 degrees. Walking the other way (`direction = -1`) gives the same point and the opposite heading.
- `on_sidewalk(x, y, block)` reports whether a point lies in the block's sidewalk strip (inside the outer square minus the building lot area). The self-test samples 200 positions per block and direction to prove the loop stays on the sidewalk and the heading faces along it.
- All functions here are pure Python. No Panda3D objects are used, so the tests and spawner share the same math.

## Person mesh and colors

`build_pedestrian` in `system.py` builds one mesh with `make_boxes` from 7 boxes: two legs (pants), torso and two arms (shirt), head (skin), and hair (hair). That is 84 triangles and one draw call per person. The mesh faces +Y with feet at z = 0; the scene node is placed at z = 0.15 (`SIDEWALK_HEIGHT`, the top of the sidewalk). Colors come from fixed palettes seeded by the system's random stream: 8 shirts (including pink, blue, yellow, white, green, orange, purple, teal), 4 pants, 4 skin tones, and 4 hair colors (including pink hair).

## Walking AI

`Pedestrian.advance(dt, focus, car_speed)` runs each frame:

- **Walk.** Move `s` forward or backward around the loop at `walk_speed` (0.9 to 1.5 m/s, picked at spawn). Update the scene node position and heading.
- **Pause.** While walking at normal speed, a person pauses with probability 0.04 per second. A pause lasts 1 to 3 seconds (seeded random per person). During a pause the node stays still.
- **Hurry.** When the person is within 12 m (`HURRY_RADIUS`) of the car and the car moves faster than 2 m/s (`HURRY_MIN_CAR_SPEED`), the person hurries. Walking speed is 1.6 times normal (`HURRY_FACTOR`), no new pause starts, and an active pause ends at once so the person walks away. A stopped or slow car does not cause hurry.
- **No physics.** People have no Bullet body. They stay on their sidewalk loop and do not collide with the player car, traffic cars, or each other. The player car can drive through them for now.

## Spawning and removal

`PedestrianSystem` mirrors the traffic system:

- **Cap and ring.** Up to 16 people (`MAX_PEDESTRIANS`). People spawn on the sidewalk loops of loaded chunks (`sidewalk_pose`), at 25 to 110 m from the player, at least 1.6 m apart. A candidate that misses the ring or spacing is rejected; each spawn tries up to 64 candidates (160 in `preload`).
- **Interval.** While below the cap, the system spawns at most one person per 0.4 s, and fills the whole ring at once on start, reset, and preload.
- **Removal.** A person is removed when it is more than 150 m from the player or when its block's chunk is no longer in the loaded set. Removed people free their scene node.
- **Pause and benchmark.** The game loop does not run in pause, so people freeze in pause and continue on resume, like traffic and the car. The reset key calls `preload` for people around the car. `--benchmark` starts in the game, so people are present and the result includes `pedestrians` and `pedestrians_update_max_ms`.
- **Determinism.** A fixed seed (`PEDESTRIAN_SEED = 20260824`) makes spawn positions, colors, speeds, directions, and pauses repeatable for checks.

## HUD and minimap

- **HUD.** A new line under the traffic count shows `Pedestrians: N`. It hides with the rest of the HUD behind menus.
- **Minimap.** Up to 16 small cyan dots (`PEDESTRIAN_DOT = 0.010`, `PEDESTRIAN_COLOR`) show people inside the 130 m map square and hide when outside or unused. Traffic dots are unchanged.

## Measured on Linux, no window

| Check | Result |
| --- | --- |
| `--self-test` | passes in about 4.0 s; exit code 0 |
| Sidewalk loops | loop 338.0 m; corners, midpoints, wrap-around, and reverse heading checked on blocks (0, 0), (3, -2), (-4, 5); 200 samples per block and direction stay on the sidewalk with heading within 49 degrees of the travel direction (45 degrees at corners) |
| Spawn at focus (0, -20) | 16 people; all on sidewalks of loaded chunks, 25 to 110 m away, at least 1.6 m apart, feet at z = 0.15, scene node matches position, state walk, speed 0.9 to 1.5 m/s |
| Person mesh | 84 triangles (7 boxes) |
| Walk 3 s (90 steps of 1/30 s) | all 16 stay on the sidewalk; no removals or new people; max step 0.050 m (limit 0.070 m); all 16 moved at least 1 m (16 of 16) |
| Pause | a paused person stays still with pause 0.1 s left, walks on after the pause ends, then moves on the next step |
| Hurry | a 2 s pause ends at once when the car is at the person and moving 10 m/s; step 0.052 m in 1/30 s (walk speed x 1.6 x dt); hurry ends when the car speed is 0 |
| Jump 400 m ahead | old people removed on the first update; after 9 simulated seconds the ring refills to 16 people, all on loaded sidewalks within 150 m |
| Pedestrian update time | max 0.331 ms in the self-test |
| Live drive-loop probe (headless, stub camera) | 30 frames with throttle: car moved 14.6 m to 11.37 m/s; speed text 41 km/h; pedestrian text `Pedestrians: 16`; engine playing at rate 1.717 and level 1.0; 16 people walked, 2 paused, 0 near the car; 9 traffic and 15 pedestrian dots shown on the map; Esc pause stopped the engine |
| Benchmark result | includes `pedestrians` and `pedestrians_update_max_ms` |

## Windows build check (GitHub Actions, v0.10.0)

| Check | Result |
| --- | --- |
| Python self-test on Windows (`python main.py --self-test`) | passed (7 s step time) |
| EXE build | passed (80 s step time) |
| EXE self-test smoke test (`GTA6LowEnd.exe --self-test`) | passed (11 s step time) |
| Release | v0.10.0 published with `GTA6LowEnd.exe` (63,975,222 bytes); range GET returned HTTP 206 |

GitHub Actions run 50420948578 for commit `d0ac14e` completed with success (job total 135 s).

## Not checked

- The game was not viewed in a window: the build machine has no display or OpenGL. The look of the people (proportions, colors, feet on the sidewalk, corner turning, facing direction), their size next to the car and buildings, and the new HUD line and cyan map dots were not seen. The headless checks verify positions, headings, triangle count, and map dot visibility, not appearance.
- No frame time or memory number on the target laptop. Run `GTA6LowEnd.exe --benchmark 30`.
- People were not watched for a long drive, so pop-in when they spawn at 25 to 110 m and pop-out at 150 m were not seen, nor were any overlaps with lamp posts, traffic cars, or buildings at corners.
- People have no collision with the car, traffic, or each other, by design in this stage.
