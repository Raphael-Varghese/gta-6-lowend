# Version 1.0.0 Release Notes

Version 1.0.0 is the largest build: it keeps everything from versions 0.1.0 to 0.10.0 and adds delivery runs, a two-station radio, a world mission marker, a minimap target dot, a delivery chime, and a saved best score. Code: `vice_city/missions/delivery.py` (pure mission logic), `vice_city/records.py` (best score file), `vice_city/render/markers.py` (world marker), and wiring in `vice_city/app.py`, `vice_city/render/hud.py`, `vice_city/render/minimap.py`, and `vice_city/audio/manager.py`.

## What is in 1.0.0

| Area | What it does |
| --- | --- |
| City | Seeded procedural city in 100 m chunks: roads, sidewalks, 12 lamp posts, 1 or 2 buildings or a plaza per lot. 3x3 streamed chunks with a background builder, near/far LOD at 120 m, distance culling at 100 to 300 m (setting), Bullet collision for sidewalks, walls, and lamp posts. |
| Driving | Bullet raycast car, rear-wheel drive, brake and reverse, handbrake, speed-sensitive steering. Follow camera. R resets to spawn. |
| Traffic | Up to 12 lane-following cars on the road grid, right-hand lanes, 10 to 15 m/s, slowing behind cars ahead, straight/right/left at junctions, spawned 55 to 130 m away, removed past 190 m or when the chunk unloads. |
| Pedestrians | Up to 16 low-poly people on block sidewalk loops (338 m loop), 0.9 to 1.5 m/s, head turns blended at corners, random 1 to 3 s pauses, 1.6x hurry when the car is within 12 m and moving over 2 m/s, spawned 25 to 110 m away, removed past 150 m or when the chunk unloads. |
| Delivery runs (new) | Press M while driving. Pickup target on a road 50 to 120 m away, then a dropoff 140 to 320 m beyond the pickup, and so on. Target radius 12 m. Leg timer 25 to 60 s by distance. Reward = $50 + $0.80/m + $2 per second left. Best cash and deliveries saved. Press M again to cancel. |
| Radio (new) | Two looping 8 s tracks: Vice FM (chord pad, from 0.8.0) and Neon 84 (synthwave bass and arpeggio). N switches station with wrap-around. Current station shown on the HUD. Music volume setting applies to both. |
| Audio | Generated WAV files: music_loop, music_drive, engine_loop (pitch and level follow speed and throttle), ui_click, delivery_chime. Master, music, and effects volume settings. One looping music track plays from the menu through driving, pause, and settings. |
| Shell and settings | Main menu (Play, Settings, Quit), pause menu (Resume, Settings, Main Menu, Quit), settings screen: resolution (6 choices), display mode (3), FPS cap (6 choices), draw distance (5 choices), master, music, and effects volume (0 to 100% in 10% steps). Every change applies at once and is saved atomically. Mouse and keyboard control. |
| HUD and map | Speed in km/h, FPS and frame time, chunk and building counts, traffic and pedestrian counts, delivery line, radio line, and a north-up minimap (130 m range) with roads, player dot with heading, up to 12 traffic dots, up to 16 pedestrian dots, and the delivery target dot (clamped to the edge when far). |
| World marker (new) | Yellow pickup or pink dropoff marker at the target: a 24-box dotted ring 11.5 m in radius at road level and a floating cross-shaped beacon 3 boxes in size that spins at 90 degrees per second and bobs 0.4 m. Hidden behind menus. |
| Benchmark | `--benchmark` starts in the game, measures frame times, and writes display mode, draw distance, loaded chunks and buildings, traffic cars, pedestrians, radio station, update times, and scene triangles. |

## Delivery run details

- **Targets.** `sample_road_target` picks a road node within 3 road spacings of the car, a road direction, and a point along the straight lane (`lane_start` plus 0 to 88 m), then keeps it only if it is inside the requested ring. All targets are on road lanes (`is_on_road`). First pickup ring: 50 to 120 m. Each later leg: 140 to 320 m from the current position.
- **Timer.** `time_limit_for_distance(d) = clamp(18 + d / 9, 25, 60)` seconds, rounded to 0.01 s. The timer counts down only in the drive loop, so pause freezes it. A target reached on the same frame the timer hits zero counts as reached.
- **Reward.** `reward_for_leg(d, time_left) = round(50 + 0.8 * d + 2 * time_left)`, using the leg length and the time left after the last step. Cash adds up across the run; `best_cash` keeps the highest run.
- **End of a run.** When the timer reaches zero, the run goes idle, the marker clears, the target dot hides, and the HUD shows the run result and the best score. M starts a new run (cash and deliveries reset to 0, best cash stays).
- **Seeds.** The app uses `MISSION_SEED = 20261119` for target choices, so a run repeats the same targets for checks.
- **Records file.** `~/.gta6lowend/records.json` (Windows: `%USERPROFILE%\.gta6lowend\records.json`) holds `best_cash` and `best_deliveries`. Save writes a temp file and replaces the old file. Bad values fall back to 0 or clamp to 0..10,000,000; a missing or broken file gives zeros. A save failure prints a warning and does not stop the game.

## Radio details

- `AudioManager` loads the five sounds in a fixed order: music_loop (station 0), ui_click, engine_loop, delivery_chime, then music_drive (station 1).
- `set_station(index)` switches station. If music is playing, the old station stops and the new one starts as a loop at the music gain. `next_station()` wraps from the last station to the first. `apply_volumes` sets the music gain on both station handles, so switching or changing volume at any time uses the right gain.
- The music starts in the main menu (station 0), keeps playing through driving, pause, and settings, and does not start in `--benchmark` mode (as before). N works in every state.
- The delivery chime plays at each pickup and dropoff through the effects gain, so master and effects volume control it.

## Measured on Linux, no window

| Check | Result |
| --- | --- |
| `--self-test` | passes in about 4.3 s; exit code 0 |
| Delivery logic | pickup 61.93 m from the test focus with timer 25.0 s (clamped at the 25 s minimum); 1 s countdown; 12 m ring edge (12.5 m outside does not count, 11.5 m inside counts); dropoff on a road 140 to 320 m from the pickup; reward matches the formula (base, metres, seconds left); second delivery adds cash; timeout ends the run and zeros the timer; cancel stops a run; a new run resets cash and deliveries and keeps best cash |
| Road targets | 180 samples around 3 focus points: all on roads and inside the 60 to 180 m ring; an impossible 5000 to 6000 m ring returns None |
| Marker | ring 288 triangles (24 boxes), beacon 36 triangles (3 boxes); beacon spins 45 degrees per 0.5 s and bobs inside 2.8 to 3.6 m; pickup and dropoff rings swap; hidden when disabled; cleared with no target; unknown kind raises ValueError |
| Minimap target dot | pickup at +40 m shows at +40 x scale; target 400 m west clamps to the left edge (-0.166 units); dropoff color (1.0, 0.35, 0.68); hides with no target |
| HUD texts | mission and radio lines set through the real widgets; during a run the delivery line shows verb, time, cash, and best; time-up text after the timer ends |
| Records | save and load round-trip 1234 / 5; temp file replaced; negative and wrong-type values become 0; huge cash clamps to 10,000,000; boolean deliveries become 0; missing and broken files give zeros |
| App mission flow | Play, then M: pickup run starts, marker and map dot show, delivery text and radio line correct. N switches to Neon 84 and back to Vice FM. At the pickup: chime plays, state becomes dropoff, marker and map dot move. At the dropoff: delivery 1, cash $262, chime plays, best cash saved to the temp records file, HUD shows the cash. Pause hides the marker and freezes the timer; resume shows the marker again. Time out ends the run, clears the marker and map dot, and keeps the best score. M cancels a run. |
| Audio (fake handles) | 5 files load in order; 2 stations (Vice FM, Neon 84); switching while music plays stops the old station and starts the new one; wrap-around back to station 0; volume changes reach both station handles, click, chime, and engine; master 0 mutes all; shutdown stops the current station |
| Audio (real, silent backend) | 5 files load; 2 stations; engine play rate changes accepted; default OpenAL on the Linux VM falls back to the null manager and loads all 5 |
| Audio files | `music_drive.wav` 8.0 s, 22050 Hz mono 16-bit, 352,844 bytes, peak 9000, loop seam step 0; `delivery_chime.wav` 0.45 s, 19,888 bytes, peak 9000 |
| Live drive-loop probe (headless, stub camera) | 30 frames with throttle and a run active: car 11.37 m/s, mission timer 27.7 to 22.35 s, speed text 41 km/h, delivery line shows time and cash, radio line shows Vice FM, beacon moved 0.374 m in z, map target dot shown, pedestrians 16, traffic 12. N switched to Neon 84. Teleport to pickup: state dropoff, marker kind dropoff, text changes. Teleport to dropoff: delivery 1, $262, record saved to file, best 262. Esc pause: marker hidden. |

## Windows build check (GitHub Actions, v1.0.0)

| Check | Result |
| --- | --- |
| Python self-test on Windows (`python main.py --self-test`) | passed (8 s step time) |
| EXE build | passed (43 s step time) |
| EXE self-test smoke test (`GTA6LowEnd.exe --self-test`) | passed (10 s step time) |
| Release | v1.0.0 published with `GTA6LowEnd.exe` (64,319,558 bytes); range GET returned HTTP 206 |

GitHub Actions run 50422724355 for commit `765dd4d` completed with success (job total 107 s).

## Not checked

- The game was not viewed in a window: the build machine has no display or OpenGL. The look of the world marker (ring, beacon, colors, bob and spin), the minimap target dot, the delivery and radio HUD lines, the controls line with the new keys, and the main menu title with v1.0.0 were not seen. The headless checks move and read the real nodes.
- No sound was heard: the two radio tracks, the chime, and the engine were checked for gain routing, handles, track length, and loop seam only. The music_drive track is written at 120 BPM with a 3 ms fade at the loop edges; the mix and volume balance were not judged by ear.
- Target-laptop frame time and memory were not measured. The new per-frame work is small: one mission state check, one marker beacon spin and bob, and a few map dot moves. Run `GTA6LowEnd.exe --benchmark 30`.
- A full real drive to a pickup and dropoff with real keys and mouse in a window was not done. The checks teleport the car to targets and call the same app methods the key handlers call.
- Player-car collision with traffic and pedestrians, police, and other mission types are not in this build.
