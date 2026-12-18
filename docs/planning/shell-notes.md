# M7 Game Shell Notes

Stage 8 (M7) adds the game shell: a main menu, a pause menu, a settings screen, and the sound layer that makes the volume settings act on real sounds. Code: `vice_city/shell.py` (state machine, window properties, FPS cap helper), `vice_city/settings.py` (settings file, defaults, bounds, choices), `vice_city/ui/menus.py` (DirectGUI screens), `vice_city/audio/manager.py` (music loop and click), and wiring in `vice_city/app.py`.

## How it works

- **States.** `Shell` has four states: `menu`, `playing`, `paused`, and `settings`. The game starts at `menu`. `playing` can pause; `paused` can resume or go back to the menu. Settings open from the menu or pause and return to the screen that opened them. Other moves do nothing. `--benchmark` starts directly in `playing`, so frame times are measured without a menu.
- **Main menu.** Title, version line, and three rows: Play, Settings, Quit. Play starts the drive and hides the menu and the cursor.
- **Pause.** Esc in `playing` freezes the car, traffic, streaming, and input. The pause menu has Resume, Settings, Main Menu, and Quit. The game loop returns at once while the state is not `playing`, so no physics step, streaming update, or traffic update runs. The HUD is hidden behind menus.
- **Settings screen.** Rows: Resolution, Display mode, FPS cap, Draw distance, Master volume, Music volume, Effects volume, and Back. The subtitle says "Changes apply at once and are saved."
- **Input.** Menus use DirectGUI buttons. Keyboard: Up/Down selects, Left/Right changes a choice, Enter or Space chooses, and Esc goes back. Mouse: click an action button, an arrow, or a value to step it. A click plays the interface sound. The same key names (`arrow_up`, `arrow_down`, `arrow_left`, `arrow_right`, `enter`, `space`, `escape`) are registered on the app; the menu handler ignores keys while driving.
- **HUD and cursor.** The HUD is hidden in menu states and shown while driving. The cursor is shown in all menu states and hidden while driving. A window settings change keeps the cursor visible because settings are only open in menu states.
- **Saving.** Every settings change is written at once to `~/.gta6lowend/settings.json` (on Windows, `%USERPROFILE%\.gta6lowend\settings.json`). The save writes a temporary file and replaces the old file. If saving fails, the game keeps running and prints a warning.

## Settings

| Setting | Values in the screen | Default | What it changes |
| --- | --- | --- | --- |
| Resolution | 1024 x 576, 1280 x 720, 1366 x 768, 1600 x 900, 1920 x 1080, 1920 x 1200 | 1280 x 720 | Windowed window size, centered on the desktop. Kept separately when in Fullscreen or Borderless. |
| Display mode | Windowed, Borderless, Fullscreen | Windowed | Window properties: normal decorated window; undecorated window at desktop size and origin (0, 0); or fullscreen. |
| FPS cap | Uncapped, 30, 60, 90, 120, 144 | Uncapped | Game clock mode: `MNormal` for uncapped, or `MLimited` with the chosen frame rate. Uncapped now removes an earlier limit. |
| Draw distance | 100, 150, 200, 250, 300 m | 200 m | `StreamingWorld.view_distance` (distance culling). A new value is applied to the loaded chunks in the same update. |
| Master volume | 0% to 100% in 10% steps | 100% | Master gain for music and effects. |
| Music volume | 0% to 100% in 10% steps | 70% | Music gain = master x music. |
| Effects volume | 0% to 100% in 10% steps | 80% | Effect gain = master x effects. |

The file can hold values outside the screen choices. On load, numbers are clamped to safe limits: width 640..7680, height 480..4320, FPS cap 0 (uncapped) or 24..1000, draw distance 100..300 m, and volumes 0..1. An unknown display mode becomes Windowed. A value of the wrong type falls back to its default. A file from v0.7.0 or earlier has `fullscreen: true/false` and no `display_mode`; the loader moves that flag to Fullscreen or Windowed and ignores the old field. A missing or broken file gives the defaults.

## Audio for the volume settings

- **Files.** Two generated WAV files, 22050 Hz mono 16-bit: `music_loop.wav` (8.0 s, 352,844 bytes) and `ui_click.wav` (0.075 s, 3,350 bytes). `tools/make_audio.py` builds them from sine waves. There are no samples or outside audio assets. Both files are listed in `docs/asset-guide/README.md`.
- **Manager.** `AudioManager` loads the files with `loader.loadSfx`, starts the music as a loop, and plays the click. `apply_volumes` sets the music gain to master x music and the effect gain to master x effects on the loaded sound handles, including sounds that are already playing. Changing a volume row therefore changes the looping music and the click sound at once.
- **Missing device.** If loading fails, the manager keeps the gain values and the game continues without sound. On the Linux build machine there is no sound device: the default OpenAL backend falls back to Panda3D's null audio manager, loads both files, and runs without errors. The self-test forces the null audio library and checks the gain routing with fake sound handles that record `setVolume`, `setLoop`, `play`, and `stop`.
- **Scope.** The shell has one music loop and one click. Engine sound, traffic sound, and radio stations are still for the later audio stage. The music keeps playing from the main menu through driving and pause; the benchmark mode does not start it.

## Menu look

- One full-screen `DirectFrame` per screen (dark translucent background) over `aspect2d`, with light text and pink accent. The title is at the top, the subtitle under it, rows are stacked in the middle, and a help line sits near the bottom. The selected row has a translucent pink bar behind it.
- Settings rows show the label on the left, then a `<` button, the current value, and a `>` button. Action rows are centered text buttons. The value button also steps forward when clicked.
- The node count is fixed: 3 screens, 8 + 4 + 3 = 15 row widgets, plus titles and help lines. Screens are built once at startup and shown or hidden; settings refreshes the value labels. No menu nodes are added or removed during play.
- Text scales are 0.14 for the main title, 0.10 to 0.12 for other titles, 0.060 to 0.075 for rows, and 0.032 for the help line. Rows span about +-0.9 units in x, inside a 4:3 aspect ratio.

## Measured on Linux, no window

| Check | Result |
| --- | --- |
| `--self-test` | passes in about 4.0 to 4.3 s; repeated runs returned exit code 0 |
| State machine | menu, playing, paused, settings transitions checked, including settings opened from the menu and from pause |
| Window properties | Windowed 1280 x 720 centered on 1920 x 1200 at (320, 240); Borderless 1920 x 1200 undecorated at (0, 0); Fullscreen flag set |
| FPS cap helper | cap 60 calls `setMode(MLimited)` then `setFrameRate(60.0)`; cap 0 calls `setMode(MNormal)`; checked on a real `ClockObject` too |
| Settings file | all 8 fields save and load back the same; temp file is replaced; bad values clamp to safe limits; `fps_cap: 5` becomes 24; old v0.7.0 file with `fullscreen: true` becomes Fullscreen; missing and broken files give defaults |
| Live settings screen | all 7 setting rows changed through the real `GameMenus` screen using key events and DirectButton commands: resolution to 1366 x 768, display mode through Borderless, Fullscreen, and back to Windowed, FPS cap 30 then 0, draw distance 150, 100, 300, then 200 m, master 90% then 100%, music 60% then 70%, effects 70% then 80%. Each change was read back from the temporary JSON file and from the row text. |
| Draw distance effect | at chunk corner (0, 0), 100 m hides 5 of 9 chunks; 300 m hides 0; culling changes on the same update as the setting |
| Audio gains | master 0.9 gives music gain 0.63 and effects gain 0.72; music 0.6 gives 0.6; effects 0.7 gives 0.7; fake sound handles receive 0.25 / 0.2 at master 0.5, and 0 at master 0; music starts once as a loop and stops on shutdown |
| Shell audio files | both WAV files load in the self-test (silent backend); a separate run with the default OpenAL setup had no sound device and fell back to the null manager, loaded both files, and kept correct gains |
| Menu flow | mouse command on the Settings button opens settings; Back returns to the main menu; Enter on Play starts and hides menus; Esc pauses; the paused game loop leaves the accumulator and car position unchanged; pause to settings and back with Esc; pause resumes with Esc; pause to Main Menu then Play |
| Sound files | `music_loop.wav` 8.0 s, 22050 Hz mono 16-bit; `ui_click.wav` 0.075 s, 22050 Hz mono 16-bit |

## Windows build check (GitHub Actions, v0.8.0)

| Check | Result |
| --- | --- |
| Python self-test on Windows (`python main.py --self-test`) | passed (5 s step time) |
| EXE build | passed |
| EXE self-test smoke test (`GTA6LowEnd.exe --self-test`) | passed (8 s step time) |
| Release | v0.8.0 published with `GTA6LowEnd.exe` (63,942,762 bytes); range GET returned HTTP 206 |

GitHub Actions run 50413683584 for commit `48bc060` completed with success in 1 m 28 s.

## Not checked

- The game was not viewed in a window: the build machine has no display or OpenGL. The menu layout, text sizes, overlap, mouse hit areas, selected-row highlight, cursor visibility, window switching between Windowed, Borderless, and Fullscreen, and the HUD hiding were not seen. The headless check runs the real DirectGUI widgets, but it cannot show them or send real mouse clicks or key events through Panda3D's window.
- No sound was heard. The audio check proves that gain values reach Panda3D sound handles; it does not prove that the generated music and click sound good or play on the target laptop speakers.
- FPS cap 30/60/90/120/144 was not measured in a real frame loop. The check verifies the clock mode call and the per-frame rate call.
- Frame time and memory on the target laptop were not measured. Run `GTA6LowEnd.exe --benchmark 30`; `benchmark.json` now also records `display_mode` and `draw_distance`.
- Real mouse clicks use DirectButton commands, which were called directly in the test. The pixel positions of buttons in a real window were not tested.
