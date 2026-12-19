# M8 Audio and HUD Notes

Stage 9 (M8) adds the driving engine sound and the minimap to the game shell, city, and HUD. Code: `vice_city/audio/engine.py` (engine pitch and level), `vice_city/audio/manager.py` (engine loop and volume routing), `vice_city/render/minimap.py` (map dot, roads, traffic dots), `vice_city/render/hud.py` (HUD wiring), and `vice_city/app.py` (drive loop wiring and checks). The speed readout in the HUD was already there from stage 5.

## Engine sound

- **File.** `assets/audio/engine_loop.wav`, made by `tools/make_audio.py`: a 2.0 second seamless loop at 22050 Hz mono 16-bit, 88,244 bytes. It is a 75 Hz base tone with four harmonics and a half-speed (37.5 Hz) sub tone and pulse. All tones are whole cycles in the loop, so the loop point is seamless. The peak sample is 3649; the loop seam step is 187, below the largest step inside the loop (202). No samples or outside audio assets are used. The file is listed in `docs/asset-guide/README.md`.
- **Pitch and level.** `engine_target(speed_fraction, throttle)` gives the targets:
  - play rate = 0.80 + 1.80 x (0.65 x speed fraction + 0.35 x throttle), from 0.80 at idle to 2.60 at full speed and full throttle;
  - level = 0.35 + 0.65 x max(throttle, 0.7 x speed fraction), from 0.35 at idle to 1.0 at full throttle or high speed.
  - Speed fraction is `abs(speed_ms) / max_speed_ms`, capped at 1.0.
- **Smoothing.** `EngineSound.update` moves the play rate toward its target with a 6 per second approach and the level with an 8 per second approach, then calls `setPlayRate` and `setVolume` on the sound handle. A zero `dt` snaps to the target (used by reset). The play rate stays inside 0.80..2.60 and the level inside 0..1.
- **Gain.** The engine is an effect: its handle volume is master volume x effects volume x engine level. Changing the master or effects volume row reaches the engine at once through `apply_volumes`. The music gain is unchanged from stage 8.
- **When it plays.** The engine loop starts when a drive starts or resumes (`_enter_playing`), follows the car every frame in `_update_feedback`, and stops in pause, settings, and the main menu (`_show_shell_screen`). The reset key snaps the engine to idle. Reset and shutdown stop it cleanly; starting it twice does not restart the sound.
- **No device.** If the engine file is missing or no sound device is present, the loop is skipped and the drive still runs. On the Linux build machine OpenAL falls back to Panda3D's null audio manager, loads all 3 sounds, and accepts play rate changes.

## Minimap

- **Place.** A square panel at the bottom-right of `aspect2d`, centred at (0.78, -0.78), half size 0.19 units (0.38 x 0.38 units, about 19% of the screen height). It has a pink border, a dark translucent background, and a small "N" marker at the top for north.
- **Scale and range.** 130 m from the centre to each edge, so 260 m across, at 0.19 / 130 = 0.00146 units per metre. North is up: world x maps to screen x and world y maps to screen up.
- **Player dot.** A bright square dot at the map centre with a short white nose. A parent frame is turned by the car heading, so the nose shows the direction of travel. The player dot stays at the centre while the map moves around it.
- **Roads.** The city roads are on a 100 m grid. The map draws 3 vertical road lines and 3 horizontal road lines (one mesh each, made from `DirectFrame`) at the road multiples nearest the car. Lines move with the car and hide when their distance from the car leaves the map. Road width is 12 m at map scale, with a 0.018 unit minimum so the lines stay visible.
- **Traffic dots.** Up to 12 yellow dots, one per traffic car (`MAX_TRAFFIC_DOTS = 12`). A dot is shown at the car's map position when it is inside the map and hidden when it is outside or unused.
- **Visibility and cost.** The minimap is hidden with the rest of the HUD behind menus and shown while driving. All nodes are built once at startup (border, background, 6 road lines, 12 traffic dots, player marker, north marker). An update only moves, shows, or hides frames, so there is no node churn while driving.

## Speed HUD and drive loop

- The speed readout (bottom-left, km/h) was added in stage 5. `_update_feedback` now updates the speed text, the engine sound, the minimap, the world stats, and the traffic count in one place per frame.
- The heading for the map comes from the car forward vector: `atan2(-forward.x, forward.y)` in degrees.

## Measured on Linux, no window

| Check | Result |
| --- | --- |
| `--self-test` | passes in about 3.5 s; exit code 0 |
| Engine targets | idle (0.80, 0.35), full (2.60, 1.0); pitch and level rise for throttle only and speed only |
| Engine sound handle | 3 audio files load (music, click, engine); engine starts once as a loop at rate 0.80 and volume 0.28; after 2 s at half speed and full throttle it reaches the target rate (2.015) and gain; master 0.5 gives volume 0.4 x level; master 0 gives 0; stops once and falls back to idle at rest; shutdown stops it |
| Real engine handle (silent backend) | loads and accepts play rate and volume changes without errors |
| Default OpenAL on the Linux VM | no sound device; falls back to the null audio manager, loads all 3 sounds, starts music and engine, engine rate 1.348 and level 0.708 after 0.1 s at 23 m/s and full throttle |
| Speed readout | 10 m/s shows "36 km/h" |
| Minimap at the origin | player dot at the centre, heading 0; 3 vertical and 3 horizontal road lines at -100 m, 0 m, +100 m on the map scale |
| Minimap at (53, -27) | vertical roads at -53 m and +47 m shown, +147 m hidden; horizontal roads at -73 m and +27 m shown, -173 m hidden; heading 90 turns the player marker to -90 degrees |
| Traffic dots | car 50 m east shows at +0.073 units; car 247 m east is hidden; car 40 m south shows at -0.058 units; 23 cars passed to the map without error; unused dots hide |
| Play/pause flow | Play starts the engine and shows the minimap; throttle raises engine rate and level through the feedback update; Esc pause stops the engine and hides the minimap; Esc resume restarts both; Main Menu stops the engine |
| Engine file | 2.0 s, 22050 Hz mono 16-bit, 88,244 bytes, peak 3649, seam step 187 vs max step 202 |

## Windows build check (GitHub Actions, v0.9.0)

| Check | Result |
| --- | --- |
| Python self-test on Windows (`python main.py --self-test`) | passed (8 s step time) |
| EXE build | passed (51 s step time) |
| EXE self-test smoke test (`GTA6LowEnd.exe --self-test`) | passed (11 s step time) |
| Release | v0.9.0 published with `GTA6LowEnd.exe` (63,958,254 bytes); range GET returned HTTP 206 |

GitHub Actions run 50419384250 for commit `160953e` completed with success in 1 m 57 s (job total 117 s).

## Not checked

- The game was not viewed in a window: the build machine has no display or OpenGL. The minimap position, size, colors, border, road line thickness, player dot, nose direction, "N" marker, traffic dots, and overlap with the speed readout or controls line were not seen. The headless check moves the real DirectGUI frames and checks their positions and visibility, but it cannot show them.
- No sound was heard. The checks prove that engine pitch and volume values reach Panda3D sound handles and that the WAV loop is seamless by sample step; they do not prove that the engine sounds like a car engine or that volume levels sound right on the target laptop speakers.
- Engine pitch changes and real playback rate over time were not heard or measured on a real audio device.
- Frame time and memory on the target laptop were not measured. Run `GTA6LowEnd.exe --benchmark 30`.
