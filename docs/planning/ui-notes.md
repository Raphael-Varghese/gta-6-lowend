# Interface notes: loading screen, HUD, and menus (v1.3.0)

These notes cover the version 1.3.0 interface work: the startup loading screen,
the redesigned HUD, the restyled menus, the flat-frame fix, what was checked,
and what was not.

## 1. What was added

- A full-screen startup **loading screen** (`vice_city/render/loading.py`).
- A **loading state** in the shell (`vice_city/shell.py`: `LOADING`, `finish_loading()`).
- A redesigned **HUD** with panels, a speed panel, and a controls strip
  (`vice_city/render/hud.py`).
- Restyled **menus** with a dim overlay, accent rules, pill buttons, value
  boxes, and a fan-project note (`vice_city/ui/menus.py`).
- A fix that makes every flat UI frame draw (`PGFrameStyle.TFlat` instead of
  `relief=None`), including the minimap (`vice_city/render/minimap.py`).

No image files, no new fonts, and no new packages were added.

## 2. Flat-frame fix (the main UI bug found in 1.3.0)

In Panda3D's DirectGui, `relief=None` turns into `PGFrameStyle.TNone`, which
draws **no frame at all**. A DirectFrame with `frameColor` and `frameSize` but
`relief=None` is invisible, and a DirectButton with `relief=None` shows only
its text. Versions 0.8.0 to 1.2.0 used `relief=None` on every colored frame,
so the menu dim overlay, row highlight bands, button backgrounds, value boxes,
and the whole minimap (background, pink border, roads, traffic and pedestrian
dots, player dot and nose, target dot) did not draw. Only text and the 3D scene
were visible behind the menus.

Version 1.3.0 passes `PGFrameStyle.TFlat` (value 1) to every DirectFrame and
DirectButton that has a visible color. The self-test now walks every UI widget
with a visible state color and fails if its frame type is not `TFlat`:

- 220 visible frame states were checked in the self-test (menus, highlights,
  buttons, value boxes, arrows, HUD panel borders, backgrounds, side strips,
  controls bar, minimap frames).
- The loading screen probe checks its own root and child frames the same way.

This was verified in code and by the headless self-test only. No window was
opened here, so the first real look at the fixed panels is on the user's
machine.

## 3. Loading screen

- The game now starts in shell state `LOADING`. `GameApp.__init__` creates the
  window, applies the window settings, shows the cursor, builds the
  `LoadingScreen`, and draws one frame with `graphicsEngine.renderFrame()`
  before the heavy world build starts.
- The build runs in seven stages. After each stage the app updates the bar and
  draws one frame so the window shows real progress:

| Stage | Bar | Work done before the update |
| --- | --- | --- |
| Starting the game engine | 0% | window, settings, loading screen |
| Lighting the city | 8% | renderer, Bullet car, scene, car model |
| Loading city blocks | 22% | 3x3 near chunk preload |
| Building the distant skyline | 48% | LOD ring preload |
| Filling the streets | 78% | traffic and pedestrian preload |
| Preparing audio and menus | 92% | audio, HUD, menus, input |
| Ready to drive | 100% | loading screen raised above the HUD, one frame, then finished |

- Screen contents (aspect2d coordinates, scaled for any aspect ratio):
  title scale 0.20 at z 0.44, gold accent rule at z 0.285, subtitle scale
  0.045 at z 0.20, stage line and percent at z -0.198, progress bar centred at
  x -0.62 to 0.62 and z -0.26 (half height 0.022, pink edge, dark track, pink
  fill, gold leading cap that hides below 2% fill), tip line at z -0.47, footer
  with the stage name at z -0.88, plus dark top and bottom sunset bands with a
  pink horizon and gold hairlines.
- Six tips rotate when the stage name changes. The same stage never changes
  the tip.
- `set_progress` clamps values below 0, above 1, NaN, infinity, and non-numbers
  to 0% or 100% without errors.
- When the build ends, the app sets 100% ("Ready to drive"), draws one last
  frame, calls `shell.finish_loading()` (LOADING -> MENU), hides the loading
  screen, and shows the main menu. The HUD is hidden during loading.
- While in `LOADING`, `start_game`, `pause`, `resume`, `open_settings`,
  `close_settings`, and `to_menu` all return False; `finish_loading()` works
  once. Esc does nothing in `LOADING`.
- If `renderFrame()` raises on a driver, the app prints one warning and stops
  drawing loading frames; the build continues and the game still starts.
- `--self-test` and `--benchmark` skip the loading screen (they use no window
  and the in-game start, and must stay synchronous).

## 4. HUD layout

All positions are in aspect2d units. `aspect = max(getAspectRatio(), 1.2)`,
`left = -aspect + 0.04`; the left edge therefore follows the window aspect and
stays on screen at 4:3, 16:10, and 16:9.

| Block | Place | Content |
| --- | --- | --- |
| Status panel | x left..left+1.36, z 0.725..0.985 | title + version, FPS + frame time (right aligned), world line, traffic, pedestrians |
| Mission panel | x left..left+1.36, z 0.445..0.700 | delivery line, radio line |
| Speed panel | x left..left+0.74, z -0.905..-0.595 | "SPEED" label and a 0.14-scale speed readout |
| Controls strip | between speed panel and minimap, z -0.987..-0.923 | one-line controls text, scale fitted to the gap (max 0.030, min 0.016) |
| Minimap | bottom-right, centre (0.78, -0.78), half size 0.19 | unchanged logic, frames now visible |

- Panels are two flat frames (a pink border frame behind a dark blue frame,
  colors shared with the minimap) plus a thin gold strip on the left edge.
- World line format:
  `Chunks 9 (4 near, 5 far, 0 culled) | LOD 40 | Bldgs 46 | cell (0,-1)`.
  The old line was longer than the new panel is wide.
- Other HUD lines keep their exact text and formats (speed `36 km/h`,
  `Traffic: 12 cars`, `Pedestrians: 16`, mission and radio lines).
- `set_visible` shows and hides all text, panels, and the minimap together.
- Measured text fit (default font, raw width x scale): world line 0.78 of 1.29
  available; title + worst-case FPS + 0.07 gap 0.94 of 1.29; worst-case delivery
  line 0.85 of 1.29; radio line 0.49 of 1.29; speed `120 km/h` 0.58 of 0.665;
  controls text 1.04 of 1.06 available at 4:3 (bar width 1.10) and 1.31 of 1.50
  at 16:9 (bar width 1.54), 1.30 of 1.32 at 16:10; loading title/tips max 1.52;
  self-test limit 3.0.

## 5. Menus

- Screens: main (Play, Settings, Quit), pause (Resume, Settings, Main Menu,
  Quit), settings (10 rows: resolution, display mode, FPS cap, draw distance,
  graphics detail, renderer, master volume, music volume, effects volume,
  Back). Rows and keyboard/mouse logic are unchanged.
- Each screen root is a flat full-screen overlay (dark purple, alpha 0.84)
  behind its children, with a title, a gold accent rule, a subtitle, and a
  footer hint. The main menu adds the note "Unofficial fan prototype. Not
  affiliated with Rockstar Games."
- Action buttons are full-width pills: `frameSize=(-10.6, 10.6, -0.72, 0.72)`
  at scale 0.072 (1.53 x 0.104 on screen), text centered, state colors
  (ready, pressed, rollover, disabled) = dark, pink, lighter purple, dim.
- Choice rows: label at x -0.80, `<` arrow at x -0.08, value pill centred at
  x 0.29 (auto width, gold text, dark box), `>` arrow at x 0.67; arrows are
  0.10 x 0.10 squares. The focused row shows a pink band from x -0.84 to 0.84,
  half height 0.057.

| Screen | Title z | Accent z | Subtitle z | First row z | Spacing | Rows | Last row bottom | Footer z |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Main | 0.56 | 0.435 | 0.355 | 0.17 | 0.145 | 3 | -0.172 | -0.78 (note -0.865) |
| Pause | 0.56 | 0.435 | 0.36 | 0.17 | 0.14 | 4 | -0.302 | -0.80 |
| Settings | 0.68 | 0.525 | 0.585 | 0.405 | 0.107 | 10 | -0.610 | -0.86 |

The self-test checks that every screen's rows (plus the 0.06 focus half
height) sit between the accent rule and the footer, that no settings label
reaches the left arrow, and that the widest value pill stays within 0.149
of its centre (limit 0.25).

## 6. Checks run on Linux (v1.3.0)

- `python -m compileall -q vice_city tools main.py`: passed.
- `python main.py --self-test`: passed, exit 0, about 6.5 seconds, silent
  audio backend, no window. New UI info:
  `loading_tips: 6, loading_stages_checked: 4, flat_frames_checked: 220,
  hud_panels: 3, menu_rows_checked: 17, controls_scale: 0.0237,
  max_loading_text_width: 1.52, max_settings_value_half: 0.149`.
- Headless startup probe (window forced to "none", fake camera, real startup
  path with the loading state):
  - startup 0.282 s, `load_time_seconds` 0.193 s, no frame errors (no window
    exists to draw into);
  - end state `menu`, main menu shown, HUD hidden, loading hidden; loading
    fraction 1.0, "100%", stage "Ready to drive", tip index 0 after six stage
    changes;
  - loading root is the last child of `aspect2d` after `bring_to_front()`;
  - minimap frames are type 1 (TFlat) with visible colors;
  - Play button command: state `playing`, HUD panels visible, minimap visible;
  - 90 task steps at 1/60 s: FPS and HUD lines update, world line reads
    `Chunks 9 (4 near, 5 far, 0 culled) | LOD 40 | Bldgs 46 | cell (0,-1)`,
    traffic 12, pedestrians 16, radio "Vice FM", mission line correct;
  - Esc: `paused`, pause menu shown, HUD and all panel frames hidden;
  - Pause -> Main Menu: `menu`, main menu shown; destroy clean.
- The probe cannot show pixels. Frame drawing on a real GPU is not tested here.

## Windows build check (GitHub Actions, v1.3.0)

Run [51640522045](https://github.com/Raphael-Varghese/gta-6-lowend/actions/runs/51640522045),
commit `35fecaf`, on `windows-latest` with Python 3.12 and Panda3D 1.10.16. All
steps passed; the job ran from 18:06:45 to 18:08:45 UTC (2 min 0 s).

| Step | Time (UTC) | Duration | Result |
| --- | --- | --- | --- |
| Self-test with Python (no window) | 18:07:17 – 18:07:24 | 7 s | passed |
| Build EXE (`pyinstaller --clean --noconfirm GTA6LowEnd.spec`) | 18:07:24 – 18:08:08 | 44 s | passed |
| Smoke test EXE (`GTA6LowEnd.exe --self-test`) | 18:08:08 – 18:08:19 | 11 s | passed, exit 0 |
| Create GitHub Release | 18:08:19 – 18:08:41 | 22 s | passed |

- Release: <https://github.com/Raphael-Varghese/gta-6-lowend/releases/tag/v1.3.0>,
  name "v1.3.0 - Release 1.3: Loading Screen and Interface Redesign",
  tag `v1.3.0` on commit `35fecaf`, draft false, prerelease false.
- Asset `GTA6LowEnd.exe` is attached and is rebuilt on every push to `main`
  (documentation commits too), so its byte size and SHA-256 change a little
  between rebuilds. First passing build (run 51640522045): 64,404,137 bytes,
  SHA-256
  `03a7b9b7637bba34cdc473aa9bacd42a7f94c47441a30bcb43477d7a04ce6b06`; a
  range request on the download URL answered HTTP 206 with
  `bytes 0-99/64404137`.
- What the EXE smoke test proves: the frozen single-file EXE runs the full
  self-test, including the new loading-screen probe, the flat-relief check on
  220 visible frame states, the menu and HUD fit checks, and the 10.8 km LOD
  drive, in 11 s. No Python modules or data files are missing from the package.
- Local Linux note: one of five self-test runs during this stage hit the old
  streaming timing check (21.7 ms against a 16.7 ms limit) on the shared build
  VM; the other runs passed at 3.4 to 11.9 ms, and both Windows runs passed.
  The timing check itself was not changed.

### Still not verified after the Windows run

- No window was opened on a real GPU here or on the Windows runner, so the
  loading screen, the dimmed menus with pill buttons, the HUD panels, the
  controls strip, and the now-visible minimap have not been seen on screen.
- No frame-time or memory measurement on the target laptop. Next checks on a
  real machine: run `GTA6LowEnd.exe --benchmark 30` and compare `avg_fps`,
  `avg_frame_ms`, and `max_frame_ms` in `benchmark.json`.
- First manual test on a real machine: start the EXE and watch the loading
  screen (title, bar, stages, tips, then main menu); open Settings and check
  all 10 rows and the value pills; press Play and check the four HUD panels,
  the controls strip, and the minimap; press Esc, open Settings from pause,
  and return to the main menu.
