"""Application shell for stage 9 (M8): menus, driving audio, HUD map, and the streamed city."""

from __future__ import annotations

import json
import math
import statistics
import tempfile
import time
from dataclasses import fields, replace
from pathlib import Path

from direct.showbase.ShowBase import ShowBase
from panda3d.core import ClockObject, WindowProperties, loadPrcFileData

from . import APP_NAME, __version__
from .audio.engine import (
    ENGINE_IDLE_LEVEL,
    ENGINE_IDLE_RATE,
    ENGINE_MAX_RATE,
    engine_target,
)
from .audio.manager import AudioManager
from .camera import FollowCamera
from .input import KeyboardInput
from .paths import asset_path
from .render.fps import FpsCounter, add_fps_task
from .render.hud import Hud
from .render.minimap import MAP_RANGE, MAP_SCALE
from .render.scene import build_test_scene
from .settings import (
    DISPLAY_BORDERLESS,
    DISPLAY_FULLSCREEN,
    DISPLAY_WINDOWED,
    VOLUME_KEYS,
    Settings,
    load_settings,
    save_settings,
    settings_path,
)
from .shell import (
    MENU,
    PAUSED,
    PLAYING,
    SETTINGS,
    Shell,
    apply_fps_cap,
    window_properties,
)
from .ui.menus import GameMenus
from .vehicle.car import CarInputs
from .vehicle.physics import BulletCar
from .world.chunk import (
    BLOCK_MARGIN,
    CHUNK_SIZE,
    LAMP_ALONG,
    build_chunk_data,
    chunk_for_point,
)
from .traffic.road_graph import (
    DIRECTIONS,
    LANE_OFFSET,
    ROAD_HALF_WIDTH,
    ROAD_SPACING,
    is_on_road,
    lane_end,
    lane_start,
    left_of,
    make_transition,
    owner_chunk,
    right_of,
)
from .traffic.spawner import TrafficSystem
from .world.city_generator import BLOCK_GAP, CITY_SEED, MAX_HEIGHT, generate_buildings
from .world.streaming import StreamingWorld

BENCHMARK_WARMUP_SECONDS = 1.0
STREAMING_TEST_FRAME_SLEEP = 0.0005  # seconds, lets the worker thread run in self-test
LONG_DRIVE_DISTANCE = 10800.0  # metres: 5 minutes at 36 m/s (about 130 km/h)
LONG_DRIVE_STEP = 5.0  # metres per streaming update on the long drive check


class GameApp(ShowBase):
    """Panda3D application with a menu shell around the streamed city and traffic."""

    def __init__(
        self,
        settings: Settings,
        self_test: bool = False,
        start_in_game: bool = False,
    ) -> None:
        super().__init__(windowType="none" if self_test else "onscreen")
        self.settings = settings.normalized()
        self._self_test = self_test
        self._settings_file = settings_path()
        self._save_error: str | None = None
        self._fps_task = None
        self._accumulator = 0.0
        self.shell = Shell(PLAYING if start_in_game else MENU)

        self.car = BulletCar(self.render)
        self.scene = build_test_scene(self)
        self.scene.car_model.reparentTo(self.car.chassis)
        self.scene.car_model.setPos(0.0, 0.0, -self.car.tuning.rest_height)
        self.streaming = StreamingWorld(
            self.render,
            self.car.world,
            view_distance=float(self.settings.draw_distance),
        )
        self.streaming.preload(self.car.get_state().position)
        self.traffic = TrafficSystem(self.render)
        self.traffic.preload(self.car.get_state().position, self.streaming.loaded_coords())
        self.audio = AudioManager(
            self.loader,
            master_volume=self.settings.master_volume,
            music_volume=self.settings.music_volume,
            effects_volume=self.settings.effects_volume,
        )

        self.hud = Hud(self)
        self.menus = GameMenus(
            self,
            lambda: self.settings,
            {
                "on_play": self._on_play,
                "on_resume": self._on_resume,
                "on_open_settings": self._open_settings,
                "on_close_settings": self._close_settings,
                "on_main_menu": self._return_to_main_menu,
                "on_quit": self.userExit,
                "on_change": self._change_settings,
                "on_sound": lambda: self.audio.play_effect("click"),
            },
        )
        self.input = KeyboardInput(self, on_reset=self._on_reset_requested)

        if self_test:
            self.menus.hide_all()
            self._run_self_test()
            return

        self._apply_window_settings()
        self._apply_fps_cap()
        self._apply_audio_volumes()
        self.hud.set_world_stats(self.streaming.stats)
        self.hud.set_traffic_count(self.traffic.stats.cars)
        self._fps = FpsCounter(self.hud.fps_text)
        self._fps_task = add_fps_task(self.taskMgr, self._fps)
        self.follow_camera = FollowCamera(self.cam, self.car.chassis)
        self.follow_camera.snap()
        self._register_shell_keys()
        self.taskMgr.add(self._update, "car-update")
        if self.shell.state == PLAYING:
            self._enter_playing()
        else:
            self.audio.start_music()
            self._show_shell_screen(MENU)

    def destroy(self) -> None:
        audio = getattr(self, "audio", None)
        if audio is not None:
            audio.shutdown()
        menus = getattr(self, "menus", None)
        if menus is not None:
            menus.destroy()
        traffic = getattr(self, "traffic", None)
        if traffic is not None:
            traffic.shutdown()
        streaming = getattr(self, "streaming", None)
        if streaming is not None:
            streaming.shutdown()
        super().destroy()

    # -- settings, display, and audio --------------------------------------

    def _desktop_size(self) -> tuple[int, int] | None:
        try:
            width = int(self.pipe.getDisplayWidth())
            height = int(self.pipe.getDisplayHeight())
            if width > 0 and height > 0:
                return (width, height)
        except Exception:
            pass
        return None

    def _apply_window_settings(self) -> None:
        if self._self_test or self.win is None:
            return
        props = window_properties(
            self.settings,
            f"{APP_NAME} v{__version__}",
            desktop_size=self._desktop_size(),
            cursor_hidden=(self.shell.state == PLAYING),
        )
        self.win.requestProperties(props)
        self.disableMouse()

    def _set_cursor_hidden(self, hidden: bool) -> None:
        if self._self_test or self.win is None:
            return
        props = WindowProperties()
        props.setCursorHidden(hidden)
        self.win.requestProperties(props)

    def _apply_fps_cap(self) -> None:
        apply_fps_cap(ClockObject.getGlobalClock(), self.settings.fps_cap)

    def _apply_draw_distance(self) -> None:
        self.streaming.view_distance = float(self.settings.draw_distance)

    def _apply_audio_volumes(self) -> None:
        self.audio.apply_volumes(
            self.settings.master_volume,
            self.settings.music_volume,
            self.settings.effects_volume,
        )

    def _change_settings(self, changes: dict) -> None:
        """Apply changed settings at once and save the settings file."""
        updated = replace(self.settings, **changes).normalized()
        for field in fields(Settings):
            setattr(self.settings, field.name, getattr(updated, field.name))
        if any(key in changes for key in ("width", "height", "display_mode")):
            self._apply_window_settings()
        if "fps_cap" in changes:
            self._apply_fps_cap()
        if "draw_distance" in changes:
            self._apply_draw_distance()
        if any(key in changes for key in VOLUME_KEYS):
            self._apply_audio_volumes()
        if "draw_distance" in changes:
            # Apply culling now, so the world behind a menu changes at once.
            self.streaming.update(self.car.get_state().position)
        try:
            save_settings(self.settings, self._settings_file)
            self._save_error = None
        except OSError as exc:
            self._save_error = str(exc)
            print(f"Warning: could not save settings: {exc}")
        self.menus.refresh()

    # -- shell flow --------------------------------------------------------

    def _register_shell_keys(self) -> None:
        self.accept("escape", self._on_escape)
        for key in ("arrow_up", "arrow_down", "arrow_left", "arrow_right", "enter", "space"):
            self.accept(key, self._on_ui_key, [key])

    def _on_ui_key(self, key: str) -> None:
        if self.shell.state == PLAYING:
            return
        self.menus.handle_key(key)

    def _on_escape(self) -> None:
        state = self.shell.state
        if state == SETTINGS:
            self._close_settings()
        elif state == PAUSED:
            self._on_resume()
        elif state == PLAYING:
            self._pause_game()
        else:
            self.userExit()

    def _on_reset_requested(self) -> None:
        if self.shell.state == PLAYING:
            self._reset_car()

    def _show_shell_screen(self, state: str) -> None:
        self._accumulator = 0.0
        self.input.clear()
        self.audio.stop_engine()
        self.hud.set_visible(False)
        self.menus.show(state)
        self._set_cursor_hidden(False)

    def _enter_playing(self) -> None:
        self._accumulator = 0.0
        self.input.clear()
        self.menus.hide_all()
        self.hud.set_visible(True)
        self._set_cursor_hidden(True)
        self.audio.start_engine()

    def _on_play(self) -> None:
        if self.shell.start_game():
            self._enter_playing()

    def _pause_game(self) -> None:
        if self.shell.pause():
            self._show_shell_screen(PAUSED)

    def _on_resume(self) -> None:
        if self.shell.resume():
            self._enter_playing()

    def _open_settings(self) -> None:
        if self.shell.open_settings():
            self._show_shell_screen(SETTINGS)

    def _close_settings(self) -> None:
        if self.shell.close_settings():
            self._show_shell_screen(self.shell.state)

    def _return_to_main_menu(self) -> None:
        if self.shell.to_menu():
            self._show_shell_screen(MENU)

    # -- game loop ---------------------------------------------------------

    def _update(self, task):
        if self.shell.state != PLAYING:
            return task.cont
        clock = ClockObject.getGlobalClock()
        dt = min(clock.getDt(), 0.25)
        tuning = self.car.tuning
        inputs = self.input.inputs()

        self._accumulator += dt
        steps = 0
        while self._accumulator >= tuning.fixed_step and steps < tuning.max_steps_per_frame:
            self.car.apply_inputs(inputs, tuning.fixed_step)
            self.car.step(tuning.fixed_step)
            self._accumulator -= tuning.fixed_step
            steps += 1
        if steps == tuning.max_steps_per_frame:
            self._accumulator = 0.0  # drop the backlog after a long stall

        self.follow_camera.update(dt)
        state = self.car.get_state()
        stats = self.streaming.update(state.position)
        self.traffic.update(dt, state.position, self.streaming.loaded_coords())
        self._update_feedback(dt, inputs, state, stats)
        return task.cont

    def _update_feedback(self, dt, inputs, state, stats) -> None:
        """Update the speed readout, engine sound, and minimap for this frame."""
        self.hud.set_speed(state.speed_ms)
        self.audio.update_engine(
            state.speed_ms, inputs.throttle, dt, self.car.tuning.max_speed_ms
        )
        heading = math.degrees(math.atan2(-state.forward.x, state.forward.y))
        self.hud.set_map(state.position, heading, self.traffic.cars)
        self.hud.set_world_stats(stats)
        self.hud.set_traffic_count(self.traffic.stats.cars)

    def _reset_car(self) -> None:
        self.car.reset()
        self._accumulator = 0.0
        self.follow_camera.snap()
        self.audio.update_engine(0.0, 0.0, 0.0, self.car.tuning.max_speed_ms)
        position = self.car.get_state().position
        self.streaming.preload(position)
        self.traffic.preload(position, self.streaming.loaded_coords())

    # -- checks and benchmark ---------------------------------------------

    def _run_self_test(self) -> None:
        """Headless checks for the city, streaming, traffic, driving, then the game shell."""
        self._run_procedural_self_test()
        self._run_streaming_self_test()
        self._run_long_drive_self_test()
        self._run_traffic_self_test()
        self._run_physics_self_test()
        self._run_shell_self_test()
        self._run_audio_hud_self_test()

    def _run_procedural_self_test(self) -> None:
        """Check the seeded city generator: determinism, bounds, gaps, variety."""
        block_min = BLOCK_MARGIN
        block_max = CHUNK_SIZE - BLOCK_MARGIN
        kwargs = {"block_min": block_min, "block_max": block_max, "chunk_size": CHUNK_SIZE}
        edge_min = block_min + BLOCK_GAP - 1e-6
        edge_max = block_max - BLOCK_GAP + 1e-6

        # 1) The same chunk and seed always give the same layout and chunk data.
        first = generate_buildings(3, -2, **kwargs)
        if first != generate_buildings(3, -2, **kwargs):
            raise RuntimeError("Procedural layout is not deterministic for the same chunk")
        if build_chunk_data(3, -2) != build_chunk_data(3, -2):
            raise RuntimeError("Chunk data is not deterministic")
        if generate_buildings(3, -2, seed=CITY_SEED + 1, **kwargs) == first:
            raise RuntimeError("A different world seed gave the same layout")

        # 2) Bounds, gaps, and height limits over 9x9 chunks around the origin.
        signatures = set()
        building_counts = set()
        heights = set()
        checked = 0
        for i in range(-4, 5):
            for j in range(-4, 5):
                checked += 1
                lots = generate_buildings(i, j, **kwargs)
                signatures.add(
                    tuple(
                        (lot.cx, lot.cy, lot.width, lot.depth, lot.height, lot.color_index, lot.is_plaza)
                        for lot in lots
                    )
                )
                buildings = [lot for lot in lots if not lot.is_plaza]
                building_counts.add(len(buildings))
                for lot in lots:
                    if lot.width < 1.0 or lot.depth < 1.0:
                        raise RuntimeError(f"Tiny lot in chunk ({i}, {j})")
                    if (
                        lot.cx - lot.width / 2.0 < edge_min
                        or lot.cx + lot.width / 2.0 > edge_max
                        or lot.cy - lot.depth / 2.0 < edge_min
                        or lot.cy + lot.depth / 2.0 > edge_max
                    ):
                        raise RuntimeError(f"Lot leaves the block or touches a sidewalk in chunk ({i}, {j})")
                    if lot.is_plaza:
                        if lot.facades:
                            raise RuntimeError(f"Plaza has window facades in chunk ({i}, {j})")
                    else:
                        if len(lot.facades) != 2:
                            raise RuntimeError(f"Building without two window facades in chunk ({i}, {j})")
                        if not 1.0 < lot.height <= MAX_HEIGHT:
                            raise RuntimeError(f"Building height out of range in chunk ({i}, {j}): {lot.height}")
                        heights.add(lot.height)
                for a in range(len(lots)):
                    for b in range(a + 1, len(lots)):
                        la, lb = lots[a], lots[b]
                        if (
                            abs(la.cx - lb.cx) < (la.width + lb.width) / 2.0 - 1e-6
                            and abs(la.cy - lb.cy) < (la.depth + lb.depth) / 2.0 - 1e-6
                        ):
                            raise RuntimeError(f"Two lots overlap in chunk ({i}, {j})")
        if len(signatures) < 70:
            raise RuntimeError(f"City layout repeats too much: {len(signatures)} designs in {checked} chunks")
        if len(building_counts) < 3:
            raise RuntimeError(f"Too little building-count variety: {sorted(building_counts)}")
        if len(heights) < 10:
            raise RuntimeError(f"Too little height variety: {len(heights)} distinct heights")

        # 3) Neighbouring chunks differ from each other.
        if generate_buildings(0, 0, **kwargs) == generate_buildings(1, 0, **kwargs):
            raise RuntimeError("Neighbouring chunks have the same layout")
        self._procedural_test_info = {
            "chunks_checked": checked,
            "distinct_designs": len(signatures),
            "building_counts": sorted(building_counts),
            "distinct_heights": len(heights),
        }

    def _run_streaming_self_test(self) -> None:
        streaming = self.streaming
        spawn = self.car.get_state().position
        stats = streaming.preload(spawn)

        # 1) A 3x3 grid around the car's chunk is loaded, with colliders.
        center = chunk_for_point(spawn.x, spawn.y)
        expected = {
            (center[0] + dx, center[1] + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
        }
        if streaming.loaded_coords() != expected:
            raise RuntimeError(f"Wrong chunks loaded at spawn: {sorted(streaming.loaded_coords())}")
        expected_colliders = sum(len(build_chunk_data(*c).colliders) for c in expected)
        if streaming.collider_count() != expected_colliders:
            raise RuntimeError(
                f"Wrong collider count: {streaming.collider_count()} vs {expected_colliders}"
            )
        if stats.loaded != 9:
            raise RuntimeError(f"Expected 9 loaded chunks, got {stats.loaded}")

        # 2) LOD switch and distance culling at known focus points.
        streaming.preload((50.0, 50.0))
        stats = streaming.update((50.0, 50.0))
        # 9 chunks centred at (-50..150, -50..150): 5 within 120 m, 4 at 141 m.
        if (stats.loaded, stats.near, stats.far, stats.hidden) != (9, 5, 4, 0):
            raise RuntimeError(
                f"Unexpected LOD counts at chunk centre: loaded={stats.loaded} near={stats.near} "
                f"far={stats.far} hidden={stats.hidden}"
            )
        own = streaming.get_chunk((0, 0))
        if own is None or own.near.isHidden() or not own.far.isHidden() or own.node.isHidden():
            raise RuntimeError("Near chunk does not show the near LOD only")
        far_chunk = streaming.get_chunk((1, 1))
        if far_chunk is None or not far_chunk.near.isHidden() or far_chunk.far.isHidden():
            raise RuntimeError("Diagonal chunk does not show the far LOD only")

        stats = streaming.update((0.0, 0.0))
        # Four chunks at 71 m (near), four at 158 m (far), one at 212 m (culled).
        if (stats.loaded, stats.near, stats.far, stats.hidden) != (9, 4, 4, 1):
            raise RuntimeError(
                f"Unexpected LOD counts at chunk corner: loaded={stats.loaded} near={stats.near} "
                f"far={stats.far} hidden={stats.hidden}"
            )
        culled = streaming.get_chunk((1, 1))
        if culled is None or not culled.node.isHidden():
            raise RuntimeError("Far corner chunk beyond view distance is not hidden")

        # Back to the chunk centre: the culled chunk is visible again.
        stats = streaming.update((50.0, 50.0))
        if stats.hidden != 0 or culled.node.isHidden():
            raise RuntimeError("Chunk did not come back after distance culling")

        # 3) Cross chunk borders while moving; prefetched chunks must be ready.
        focus = (0.0, -20.0)
        streaming.preload(focus)
        streaming_reset_ms = streaming.max_update_ms
        loaded_shortframes = 0
        max_attach = 0
        y = -20.0
        while y < 130.0:
            y += 1.0
            stats = streaming.update((0.0, y))
            max_attach = max(max_attach, stats.attached_this_frame)
            if stats.loaded != 9:
                loaded_shortframes += 1
            time.sleep(STREAMING_TEST_FRAME_SLEEP)
        end_coords = chunk_for_point(0.0, 130.0)
        expected_end = {
            (end_coords[0] + dx, end_coords[1] + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
        }
        if streaming.loaded_coords() != expected_end:
            raise RuntimeError(
                f"Wrong chunks after crossing borders: {sorted(streaming.loaded_coords())}"
            )
        expected_end_colliders = sum(len(build_chunk_data(*c).colliders) for c in expected_end)
        if streaming.collider_count() != expected_end_colliders:
            raise RuntimeError(
                f"Collider count after streaming: {streaming.collider_count()} vs {expected_end_colliders}"
            )
        if max_attach > streaming.max_attach_per_frame:
            raise RuntimeError(f"Attached {max_attach} chunks in one frame")
        if loaded_shortframes > 0:
            raise RuntimeError(f"{loaded_shortframes} frames had fewer than 9 chunks loaded")
        update_ms = streaming.max_update_ms
        if update_ms > 16.7:
            raise RuntimeError(f"Streaming update took {update_ms:.1f} ms (over one 60 FPS frame)")
        self._streaming_test_info = {
            "preload_update_max_ms": round(streaming_reset_ms, 3),
            "move_update_max_ms": round(update_ms, 3),
            "max_attach_per_frame": max_attach,
            "shortframes": loaded_shortframes,
        }

    def _run_long_drive_self_test(self) -> None:
        """Stream along a 10.8 km road (5 minutes at 36 m/s) and check for leaks."""
        streaming = self.streaming
        y = -20.0
        end_y = y + LONG_DRIVE_DISTANCE
        streaming.preload((0.0, y))
        steps_pending = 0
        max_loaded = 0
        max_ready = 0
        max_pending = 0
        max_attach = 0
        while y < end_y - 1e-9:
            y = min(y + LONG_DRIVE_STEP, end_y)
            stats = streaming.update((0.0, y))
            steps_pending += 1
            max_loaded = max(max_loaded, stats.loaded)
            max_ready = max(max_ready, stats.ready)
            max_pending = max(max_pending, stats.pending)
            max_attach = max(max_attach, stats.attached_this_frame)
            time.sleep(STREAMING_TEST_FRAME_SLEEP)

        # Let the last border settle, then check the loaded grid and colliders.
        deadline = time.perf_counter() + 2.0
        while True:
            stats = streaming.update((0.0, end_y))
            if stats.loaded == 9 or time.perf_counter() >= deadline:
                break
            time.sleep(0.002)
        center = chunk_for_point(0.0, end_y)
        expected = {
            (center[0] + dx, center[1] + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
        }
        if streaming.loaded_coords() != expected:
            raise RuntimeError(
                f"Wrong chunks after long drive: {sorted(streaming.loaded_coords())}"
            )
        expected_colliders = sum(len(build_chunk_data(*c).colliders) for c in expected)
        if streaming.collider_count() != expected_colliders:
            raise RuntimeError(
                f"Collider leak after long drive: {streaming.collider_count()} vs {expected_colliders}"
            )
        if max_loaded > 9:
            raise RuntimeError(f"Chunk leak during long drive: {max_loaded} loaded in one update")
        if max_attach > streaming.max_attach_per_frame:
            raise RuntimeError(f"Attached {max_attach} chunks in one long-drive update")
        if max_ready > 16:
            raise RuntimeError(f"Prefetch buffer grew too large: {max_ready} ready chunks")
        if max_pending > 25:
            raise RuntimeError(f"Request queue grew too large: {max_pending} pending chunks")
        self._long_drive_test_info = {
            "distance_m": LONG_DRIVE_DISTANCE,
            "updates": steps_pending,
            "max_loaded": max_loaded,
            "max_ready": max_ready,
            "max_pending": max_pending,
            "max_attach_per_frame": max_attach,
            "max_update_ms": round(streaming.max_update_ms, 3),
            "final_buildings": stats.buildings,
        }

    def _run_traffic_self_test(self) -> None:
        """Check lane geometry, spawning near the player, movement, and removal far behind."""
        # 1) Every straight, right, and left junction path joins the lanes and stays on the road.
        transitions_checked = 0
        for node in ((0, 0), (3, -2), (-4, 5)):
            bx, by = node[0] * ROAD_SPACING, node[1] * ROAD_SPACING
            for incoming in DIRECTIONS:
                incoming_end = lane_end(node, incoming)
                for outgoing in (incoming, right_of(incoming), left_of(incoming)):
                    curve = make_transition(node, incoming, outgoing)
                    outgoing_start = lane_start(node, outgoing)
                    if (
                        math.hypot(
                            curve.points[0][0] - incoming_end[0],
                            curve.points[0][1] - incoming_end[1],
                        )
                        > 1e-6
                    ):
                        raise RuntimeError("Junction path does not start at the incoming lane end")
                    if (
                        math.hypot(
                            curve.points[-1][0] - outgoing_start[0],
                            curve.points[-1][1] - outgoing_start[1],
                        )
                        > 1e-6
                    ):
                        raise RuntimeError("Junction path does not end at the outgoing lane start")
                    for px, py in curve.points:
                        if (
                            abs(px - bx) > ROAD_HALF_WIDTH + 1e-6
                            or abs(py - by) > ROAD_HALF_WIDTH + 1e-6
                        ):
                            raise RuntimeError("Junction path leaves the intersection")
                    chord = math.hypot(
                        outgoing_start[0] - incoming_end[0],
                        outgoing_start[1] - incoming_end[1],
                    )
                    if curve.length + 1e-9 < chord:
                        raise RuntimeError("Junction path is shorter than the straight line")
                    if outgoing == incoming and abs(curve.length - 2.0 * ROAD_HALF_WIDTH) > 1e-6:
                        raise RuntimeError("Straight junction path has the wrong length")
                    transitions_checked += 1

        # 2) Preload traffic around the spawn area: cars sit on right-hand lanes in the spawn ring.
        traffic = self.traffic
        focus = (0.0, -20.0)
        self.streaming.preload(focus)
        loaded = self.streaming.loaded_coords()
        traffic.preload(focus, loaded)
        if len(traffic.cars) != traffic.max_cars:
            raise RuntimeError(
                f"Expected {traffic.max_cars} traffic cars after preload, got {len(traffic.cars)}"
            )
        for car in traffic.cars:
            dist = math.hypot(car.x - focus[0], car.y - focus[1])
            if not (
                traffic.spawn_min_distance - 1e-6
                <= dist
                <= traffic.spawn_max_distance + 1e-6
            ):
                raise RuntimeError(f"Traffic car spawned {dist:.1f} m from the player")
            if car.curve is not None:
                raise RuntimeError("Traffic car did not spawn on a straight lane")
            rx, ry = right_of(car.direction)
            if car.direction[0] == 0:  # vertical road
                road_centre = round(car.x / ROAD_SPACING) * ROAD_SPACING
                offset = (car.x - road_centre) * rx
            else:  # horizontal road
                road_centre = round(car.y / ROAD_SPACING) * ROAD_SPACING
                offset = (car.y - road_centre) * ry
            if abs(offset - LANE_OFFSET) > 1e-6:
                raise RuntimeError(f"Traffic car is not on the right-hand lane: offset {offset:.2f} m")
            if owner_chunk(car.direction, car.x, car.y) not in loaded:
                raise RuntimeError("Traffic car spawned on a road chunk that is not loaded")
            if not is_on_road(car.x, car.y):
                raise RuntimeError("Traffic car spawned off the road")
        for a in range(len(traffic.cars)):
            for b in range(a + 1, len(traffic.cars)):
                ca, cb = traffic.cars[a], traffic.cars[b]
                if math.hypot(ca.x - cb.x, ca.y - cb.y) < traffic.min_spacing - 1e-6:
                    raise RuntimeError("Two traffic cars spawned too close together")

        # 3) Move for 3 seconds in 1/30 s steps with a wide loaded set, so no car is removed.
        dt = 1.0 / 30.0
        wide_loaded = {(i, j) for i in range(-4, 5) for j in range(-4, 5)}
        start_pose = {car: (car.x, car.y) for car in traffic.cars}
        steps = 90
        max_step = 0.0
        for _ in range(steps):
            before = {car: (car.x, car.y) for car in traffic.cars}
            traffic.update(dt, focus, wide_loaded)
            if len(traffic.cars) > traffic.max_cars:
                raise RuntimeError("Traffic car count went over the cap")
            for car in traffic.cars:
                if car not in before:
                    raise RuntimeError("A new traffic car appeared during the short move check")
                bx, by = before[car]
                step = math.hypot(car.x - bx, car.y - by)
                if step > max_step:
                    max_step = step
                if not is_on_road(car.x, car.y):
                    raise RuntimeError(
                        f"Traffic car left the road at ({car.x:.2f}, {car.y:.2f})"
                    )
        if set(traffic.cars) != set(start_pose):
            raise RuntimeError("Traffic cars were removed during the short move check")
        step_limit = traffic.max_speed * dt + 0.05
        if max_step > step_limit:
            raise RuntimeError(
                f"Traffic car jumped {max_step:.2f} m in one step (limit {step_limit:.2f} m)"
            )
        min_moved = None
        for car in traffic.cars:
            x0, y0 = start_pose[car]
            moved = math.hypot(car.x - x0, car.y - y0)
            if min_moved is None or moved < min_moved:
                min_moved = moved
            if moved < 15.0:
                raise RuntimeError(f"Traffic car moved only {moved:.2f} m in 3 seconds")

        # 4) Jump 400 m ahead: cars left behind must be removed and new cars spawn nearby.
        far_focus = (0.0, focus[1] + 400.0)
        self.streaming.preload(far_focus)
        far_loaded = self.streaming.loaded_coords()
        old_cars = list(traffic.cars)  # keep references, so a new car cannot reuse an old id
        traffic.update(0.05, far_focus, far_loaded)
        if any(any(car is old for old in old_cars) for car in traffic.cars):
            raise RuntimeError("Traffic cars far behind the player were not removed")
        for _ in range(20):
            traffic.update(0.1, far_focus, far_loaded)
        if not traffic.cars:
            raise RuntimeError("No new traffic cars spawned near the new player position")
        if len(traffic.cars) > traffic.max_cars:
            raise RuntimeError("Traffic car count went over the cap after respawning")
        for car in traffic.cars:
            dist = math.hypot(car.x - far_focus[0], car.y - far_focus[1])
            if dist > traffic.despawn_distance:
                raise RuntimeError(f"A traffic car stayed {dist:.1f} m from the player")
            if owner_chunk(car.direction, car.x, car.y) not in far_loaded:
                raise RuntimeError("A traffic car is on a road chunk that is not loaded")
            if not is_on_road(car.x, car.y):
                raise RuntimeError("A traffic car left the road after respawning")

        self._traffic_test_info = {
            "junction_paths_checked": transitions_checked,
            "cars_at_spawn": len(start_pose),
            "min_moved_m_3s": round(min_moved, 2),
            "max_step_m": round(max_step, 3),
            "cars_after_jump": len(traffic.cars),
            "max_update_ms": round(traffic.max_update_ms, 3),
        }

    def _run_physics_self_test(self) -> None:
        """Simulate a few seconds of driving without a window and check the result."""
        car = self.car
        dt = car.tuning.fixed_step
        spawn = car.get_state().position
        self.streaming.preload(spawn)

        def simulate(inputs: CarInputs, seconds: float) -> None:
            for _ in range(int(round(seconds / dt))):
                car.apply_inputs(inputs, dt)
                car.step(dt)

        def check_height(label: str, z: float) -> None:
            if not 0.4 < z < 1.4:
                raise RuntimeError(f"Car body height is wrong after {label}: z={z:.2f}")

        # Settle on the suspension.
        simulate(CarInputs(), 1.0)
        check_height("settle", car.get_state().position.z)

        # Throttle: the car moves forward (+Y) and gains speed.
        start = car.get_state()
        simulate(CarInputs(throttle=1.0), 3.0)
        state = car.get_state()
        if state.position.y - start.position.y < 5.0 or state.speed_ms < 3.0:
            raise RuntimeError(
                f"Car did not drive forward: moved {state.position.y - start.position.y:.2f} m, "
                f"speed {state.speed_ms:.2f} m/s"
            )
        check_height("throttle", state.position.z)

        # Brake: the car slows to a near stop.
        fast = abs(car.get_state().speed_ms)
        simulate(CarInputs(brake=1.0), 2.5)
        slow = abs(car.get_state().speed_ms)
        if fast < 8.0 or slow > 2.0:
            raise RuntimeError(f"Brake check failed: {fast:.1f} m/s to {slow:.1f} m/s")

        # Handbrake: the car slows down faster than coasting.
        car.reset()
        simulate(CarInputs(throttle=1.0), 3.0)
        fast = abs(car.get_state().speed_ms)
        simulate(CarInputs(handbrake=True), 1.0)
        slow = abs(car.get_state().speed_ms)
        if fast < 8.0 or slow > fast - 1.5:
            raise RuntimeError(f"Handbrake check failed: {fast:.1f} m/s to {slow:.1f} m/s")

        # Steering: right input turns the heading clockwise (negative).
        car.reset()
        simulate(CarInputs(throttle=1.0, steering=1.0), 2.5)
        if car.chassis.getH() > -0.2:
            raise RuntimeError(f"Car did not steer right: heading {car.chassis.getH():.2f}")
        check_height("steering", car.get_state().position.z)

        # Reset: the car is back at the spawn point.
        car.reset()
        final = car.get_state()
        sx, sy = car.tuning.spawn_position
        if abs(final.position.x - sx) > 0.01 or abs(final.position.y - sy) > 0.01:
            raise RuntimeError(f"Reset failed: {final.position}")
        if abs(final.speed_ms) > 0.01:
            raise RuntimeError(f"Reset did not stop the car: speed {final.speed_ms:.2f}")

        # Streamed building collision: find a procedural building in a loaded chunk
        # that sits on the west side of its block and is clear of the lamp posts.
        # Drive east from the road into its west wall.
        lamp_ys = (-80.0, -50.0, -20.0)
        target = None
        for ci, cj in ((0, -1), (1, -1), (-1, -1)):
            for name, (cx, cy, _cz), (w, _d, _h) in build_chunk_data(ci, cj).colliders:
                if name != "building" or cx - ci * CHUNK_SIZE > 50.0:
                    continue
                if any(abs(cy - ly) < 4.0 for ly in lamp_ys):
                    continue
                target = (ci, cj, cx, cy, w)
                break
            if target is not None:
                break
        if target is None:
            raise RuntimeError("No test building found near the spawn point")
        ci, cj, bx, by, bw = target
        wall_x = bx - bw / 2.0
        car.teleport(ci * CHUNK_SIZE + 3.0, by, -90.0)
        simulate(CarInputs(throttle=1.0), 3.0)
        wall = car.get_state()
        if wall.position.x > wall_x + 0.05:
            raise RuntimeError(f"Car passed through the building wall: x={wall.position.x:.2f}")
        if wall.position.x < wall_x - 3.0:
            raise RuntimeError(f"Car did not reach the building: x={wall.position.x:.2f}")
        if abs(wall.speed_ms) > 1.0:
            raise RuntimeError(f"Car did not stop at the wall: speed {wall.speed_ms:.2f}")
        check_height("building collision", wall.position.z)

        # Streamed lamp post collision: chunk (0, -1) west lamp at (6.4, -50).
        car.teleport(2.0, -50.0, -90.0)
        simulate(CarInputs(throttle=1.0), 1.5)
        lamp = car.get_state()
        if lamp.position.x > 6.4:
            raise RuntimeError(f"Car passed through the lamp post: x={lamp.position.x:.2f}")
        if lamp.position.x < 2.0:
            raise RuntimeError(f"Car did not move toward the lamp post: x={lamp.position.x:.2f}")

        car.reset()

    def _run_shell_self_test(self) -> None:
        """Check the shell states, every settings value, saving, audio gains, and menu keys."""
        # 1) The state machine: allowed moves work and other moves do nothing.
        shell = Shell()
        if shell.state != MENU:
            raise RuntimeError("Shell did not start at the main menu")
        for action in (shell.pause, shell.resume, shell.close_settings, shell.to_menu):
            if action():
                raise RuntimeError("Shell changed state from the main menu when it should not")
        if not shell.open_settings() or shell.state != SETTINGS:
            raise RuntimeError("Shell did not open settings from the main menu")
        if shell.start_game() or shell.pause():
            raise RuntimeError("Shell left settings through a game action")
        if not shell.close_settings() or shell.state != MENU:
            raise RuntimeError("Shell did not return from settings to the main menu")
        if not shell.start_game() or shell.state != PLAYING:
            raise RuntimeError("Shell did not start the game")
        if not shell.pause() or shell.state != PAUSED:
            raise RuntimeError("Shell did not pause")
        if shell.start_game() or shell.state != PAUSED:
            raise RuntimeError("Shell left pause when it should not")
        if not shell.open_settings() or shell.state != SETTINGS:
            raise RuntimeError("Shell did not open settings from pause")
        if not shell.close_settings() or shell.state != PAUSED:
            raise RuntimeError("Shell did not return from settings to pause")
        if not shell.resume() or shell.state != PLAYING:
            raise RuntimeError("Shell did not resume")
        if not shell.pause() or not shell.to_menu() or shell.state != MENU:
            raise RuntimeError("Shell did not return from pause to the main menu")

        # 2) Window properties for each display mode, and the FPS cap helper.
        desktop = (1920, 1200)
        windowed = Settings(width=1280, height=720, display_mode=DISPLAY_WINDOWED)
        props = window_properties(windowed, "GTA 6 Low-End", desktop, cursor_hidden=False)
        if (
            props.getTitle() != "GTA 6 Low-End"
            or props.getFullscreen()
            or props.getUndecorated()
            or (props.getXSize(), props.getYSize()) != (1280, 720)
            or (props.getXOrigin(), props.getYOrigin()) != (320, 240)
            or props.getCursorHidden()
        ):
            raise RuntimeError("Windowed window properties are wrong")
        borderless = replace(windowed, display_mode=DISPLAY_BORDERLESS)
        props = window_properties(borderless, "GTA 6 Low-End", desktop, cursor_hidden=False)
        if (
            props.getFullscreen()
            or not props.getUndecorated()
            or (props.getXSize(), props.getYSize()) != (1920, 1200)
            or (props.getXOrigin(), props.getYOrigin()) != (0, 0)
        ):
            raise RuntimeError("Borderless window properties are wrong")
        fullscreen = replace(windowed, display_mode=DISPLAY_FULLSCREEN)
        props = window_properties(fullscreen, "GTA 6 Low-End", desktop, cursor_hidden=True)
        if props.getFullscreen() is not True or props.getUndecorated() or not props.getCursorHidden():
            raise RuntimeError("Fullscreen window properties are wrong")

        class FpsProbe:
            def __init__(self):
                self.calls = []

            def setMode(self, mode):
                self.calls.append(("mode", mode))

            def setFrameRate(self, rate):
                self.calls.append(("rate", rate))

        probe = FpsProbe()
        apply_fps_cap(probe, 60)
        if probe.calls != [("mode", ClockObject.MLimited), ("rate", 60.0)]:
            raise RuntimeError(f"FPS cap 60 did not limit the clock: {probe.calls}")
        probe.calls.clear()
        apply_fps_cap(probe, 0)
        if probe.calls != [("mode", ClockObject.MNormal)]:
            raise RuntimeError(f"Uncapped FPS did not remove the limit: {probe.calls}")
        probe_clock = ClockObject()
        apply_fps_cap(probe_clock, 90)
        if probe_clock.getMode() != ClockObject.MLimited:
            raise RuntimeError("A real ClockObject was not limited")
        apply_fps_cap(probe_clock, 0)
        if probe_clock.getMode() != ClockObject.MNormal:
            raise RuntimeError("A real ClockObject stayed limited at 0 FPS cap")

        # 3) Audio gains use master x music and master x effects on real sound handles.
        for filename in ("music_loop.wav", "ui_click.wav", "engine_loop.wav"):
            if not asset_path("audio", filename).is_file():
                raise RuntimeError(f"Missing shell audio file: {filename}")
        if self.audio.loaded != 3:
            raise RuntimeError(f"Audio files did not load: {self.audio.loaded} of 3")

        class FakeSound:
            def __init__(self, path):
                self.path = path
                self.volume = 1.0
                self.loop = False
                self.plays = 0
                self.stops = 0
                self.rate = 1.0

            def setVolume(self, value):
                self.volume = value

            def setPlayRate(self, value):
                self.rate = value

            def setLoop(self, value):
                self.loop = bool(value)

            def play(self):
                self.plays += 1

            def stop(self):
                self.stops += 1

        class FakeLoader:
            def __init__(self):
                self.sounds = []

            def loadSfx(self, path):
                sound = FakeSound(path)
                self.sounds.append(sound)
                return sound

        fake_loader = FakeLoader()
        fake_audio = AudioManager(fake_loader, master_volume=1.0, music_volume=0.5, effects_volume=0.4)
        if fake_audio.loaded != 3:
            raise RuntimeError("Audio manager did not load the music, click, and engine sounds")
        fake_music, fake_click, fake_engine = fake_loader.sounds
        if (
            not fake_music.path.endswith("music_loop.wav")
            or not fake_click.path.endswith("ui_click.wav")
            or not fake_engine.path.endswith("engine_loop.wav")
        ):
            raise RuntimeError("Audio manager loaded the wrong sound files")
        if abs(fake_music.volume - 0.5) > 1e-9 or abs(fake_click.volume - 0.4) > 1e-9:
            raise RuntimeError("Initial music and effects gains are wrong")
        fake_audio.start_music()
        fake_audio.start_music()
        if fake_music.plays != 1 or not fake_music.loop:
            raise RuntimeError("Music did not start once as a loop")
        fake_audio.play_effect("click")
        if fake_click.plays != 1:
            raise RuntimeError("Click effect did not play")
        fake_audio.apply_volumes(0.5, 0.5, 0.4)
        if abs(fake_music.volume - 0.25) > 1e-9 or abs(fake_click.volume - 0.2) > 1e-9:
            raise RuntimeError("Volume changes did not reach the playing sounds")
        fake_audio.apply_volumes(0.0, 1.0, 1.0)
        if fake_music.volume != 0.0 or fake_click.volume != 0.0:
            raise RuntimeError("Master volume 0 did not mute the sounds")
        fake_audio.shutdown()
        if fake_music.stops != 1:
            raise RuntimeError("Audio shutdown did not stop the music")

        # 4) Settings file: full save/load, bad values, old fullscreen field, corrupt file.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            path = tmp_dir / "settings.json"
            sample = Settings(
                width=1600,
                height=900,
                display_mode=DISPLAY_BORDERLESS,
                fps_cap=60,
                draw_distance=250.0,
                master_volume=0.6,
                music_volume=0.4,
                effects_volume=0.8,
            )
            save_settings(sample, path)
            if load_settings(path) != sample:
                raise RuntimeError("Saved settings did not load back the same")
            if path.with_name(path.name + ".tmp").exists():
                raise RuntimeError("Temporary settings file was left behind")

            bad_path = tmp_dir / "bad.json"
            bad_path.write_text(
                json.dumps(
                    {
                        "width": 10,
                        "height": "x",
                        "display_mode": "weird",
                        "fps_cap": -5,
                        "draw_distance": 9999,
                        "master_volume": 4.0,
                        "music_volume": -2.0,
                        "effects_volume": "loud",
                        "unknown": 1,
                    }
                ),
                encoding="utf-8",
            )
            bad = load_settings(bad_path)
            if (
                bad.width != 640
                or bad.height != 720
                or bad.display_mode != DISPLAY_WINDOWED
                or bad.fps_cap != 0
                or bad.draw_distance != 300.0
                or bad.master_volume != 1.0
                or bad.music_volume != 0.0
                or bad.effects_volume != 0.8
            ):
                raise RuntimeError(f"Bad settings values were not clamped safely: {bad}")
            low_cap_path = tmp_dir / "low_cap.json"
            low_cap_path.write_text(json.dumps({"fps_cap": 5}), encoding="utf-8")
            if load_settings(low_cap_path).fps_cap != 24:
                raise RuntimeError("A too-low positive FPS cap was not raised to 24")

            old_path = tmp_dir / "old.json"
            old_path.write_text(
                json.dumps({"width": 1280, "height": 720, "fullscreen": True, "fps_cap": 30}),
                encoding="utf-8",
            )
            old = load_settings(old_path)
            if (
                old.display_mode != DISPLAY_FULLSCREEN
                or old.width != 1280
                or old.height != 720
                or old.fps_cap != 30
                or old.draw_distance != 200.0
                or old.master_volume != 1.0
                or old.music_volume != 0.7
                or old.effects_volume != 0.8
            ):
                raise RuntimeError(f"Old 0.7.0 settings did not migrate: {old}")
            broken_path = tmp_dir / "broken.json"
            broken_path.write_text("{not json", encoding="utf-8")
            for missing in (tmp_dir / "missing.json", broken_path):
                if load_settings(missing) != Settings():
                    raise RuntimeError(f"Invalid settings file did not give defaults: {missing}")

            # 5) Drive the real menu screens with the app callbacks and a temp settings file.
            original = replace(self.settings)
            saved_path = self._settings_file
            live_path = tmp_dir / "live_settings.json"

            def set_live_settings(values: Settings) -> None:
                for field in fields(Settings):
                    setattr(self.settings, field.name, getattr(values, field.name))

            def press(key: str) -> None:
                if not self.menus.handle_key(key):
                    raise RuntimeError(f"Menu did not handle key {key!r} in {self.menus.visible}")

            def ui_text(name: str, expected: str) -> None:
                text = self.menus.settings_screen.value_text(name)
                if text != expected:
                    raise RuntimeError(f"Settings row {name} shows {text!r}, expected {expected!r}")

            def saved(expected: dict) -> None:
                data = json.loads(live_path.read_text(encoding="utf-8"))
                for key, value in expected.items():
                    if data.get(key) != value:
                        raise RuntimeError(
                            f"Saved setting {key} is {data.get(key)!r}, expected {value!r}"
                        )

            def close(a: float, b: float, label: str) -> None:
                if abs(a - b) > 1e-6:
                    raise RuntimeError(f"{label}: got {a}, expected {b}")

            try:
                set_live_settings(Settings())
                self._settings_file = live_path
                self._apply_draw_distance()
                self._apply_audio_volumes()
                self._apply_fps_cap()
                self.shell = Shell(MENU)
                self.menus.show(MENU)

                # Main menu -> Settings with the mouse command of the Settings button.
                self.menus.main_screen.rows[1].button["command"]()
                if self.shell.state != SETTINGS or self.menus.visible != SETTINGS:
                    raise RuntimeError("Main menu did not open the settings screen")
                if not self.menus.settings_screen.rows[0].spec.name == "resolution":
                    raise RuntimeError("Settings screen does not start at resolution")

                # Resolution: 1280x720 -> 1366x768 with the mouse command of the > arrow.
                self.menus.settings_screen.rows[0].right["command"]()
                if (self.settings.width, self.settings.height) != (1366, 768):
                    raise RuntimeError("Resolution did not change to 1366 x 768")
                ui_text("resolution", "1366 x 768")
                saved({"width": 1366, "height": 768})
                props = window_properties(self.settings, "GTA 6 Low-End", desktop, False)
                if (props.getXSize(), props.getYSize()) != (1366, 768):
                    raise RuntimeError("Resolution did not reach the window properties")

                # Display mode: windowed -> borderless -> fullscreen -> windowed.
                press("arrow_down")
                press("arrow_right")
                if self.settings.display_mode != DISPLAY_BORDERLESS:
                    raise RuntimeError("Display mode did not change to borderless")
                ui_text("display_mode", "Borderless")
                saved({"display_mode": DISPLAY_BORDERLESS})
                props = window_properties(self.settings, "GTA 6 Low-End", desktop, False)
                if (
                    props.getFullscreen()
                    or not props.getUndecorated()
                    or (props.getXSize(), props.getYSize()) != desktop
                ):
                    raise RuntimeError("Borderless mode did not reach the window properties")
                press("arrow_right")
                if self.settings.display_mode != DISPLAY_FULLSCREEN:
                    raise RuntimeError("Display mode did not change to fullscreen")
                ui_text("display_mode", "Fullscreen")
                saved({"display_mode": DISPLAY_FULLSCREEN})
                props = window_properties(self.settings, "GTA 6 Low-End", desktop, False)
                if not props.getFullscreen() or props.getUndecorated():
                    raise RuntimeError("Fullscreen mode did not reach the window properties")
                press("arrow_right")
                if self.settings.display_mode != DISPLAY_WINDOWED:
                    raise RuntimeError("Display mode did not wrap back to windowed")
                ui_text("display_mode", "Windowed")
                saved({"display_mode": DISPLAY_WINDOWED})

                # FPS cap: uncapped -> 30 -> uncapped.
                press("arrow_down")
                press("arrow_right")
                if self.settings.fps_cap != 30:
                    raise RuntimeError("FPS cap did not change to 30")
                if ClockObject.getGlobalClock().getMode() != ClockObject.MLimited:
                    raise RuntimeError("FPS cap 30 did not limit the game clock")
                ui_text("fps_cap", "30 FPS")
                saved({"fps_cap": 30})
                press("arrow_left")
                if self.settings.fps_cap != 0:
                    raise RuntimeError("FPS cap did not return to uncapped")
                if ClockObject.getGlobalClock().getMode() != ClockObject.MNormal:
                    raise RuntimeError("Uncapped FPS did not remove the clock limit")
                ui_text("fps_cap", "Uncapped")
                saved({"fps_cap": 0})

                # Draw distance: 200 -> 150 -> 100 -> 300 -> 200 m, with real culling.
                press("arrow_down")
                press("arrow_left")
                if self.settings.draw_distance != 150.0 or self.streaming.view_distance != 150.0:
                    raise RuntimeError("Draw distance did not change to 150 m")
                ui_text("draw_distance", "150 m")
                saved({"draw_distance": 150.0})
                press("arrow_left")
                if self.settings.draw_distance != 100.0 or self.streaming.view_distance != 100.0:
                    raise RuntimeError("Draw distance did not change to 100 m")
                saved({"draw_distance": 100.0})
                self.streaming.preload((0.0, 0.0))
                stats = self.streaming.update((0.0, 0.0))
                if stats.hidden != 5:
                    raise RuntimeError(f"Draw distance 100 m hid {stats.hidden} chunks, expected 5")
                for _ in range(4):
                    press("arrow_right")
                if self.settings.draw_distance != 300.0 or self.streaming.view_distance != 300.0:
                    raise RuntimeError("Draw distance did not change to 300 m")
                stats = self.streaming.update((0.0, 0.0))
                if stats.hidden != 0:
                    raise RuntimeError(f"Draw distance 300 m hid {stats.hidden} chunks, expected 0")
                press("arrow_left")
                press("arrow_left")
                if self.settings.draw_distance != 200.0 or self.streaming.view_distance != 200.0:
                    raise RuntimeError("Draw distance did not return to 200 m")
                ui_text("draw_distance", "200 m")
                saved({"draw_distance": 200.0})

                # Master, music, and effects volumes change real audio gains and save.
                press("arrow_down")
                press("arrow_left")
                close(self.settings.master_volume, 0.9, "Master volume setting")
                close(self.audio.music_gain, 0.9 * 0.7, "Music gain with master 0.9")
                close(self.audio.effects_gain, 0.9 * 0.8, "Effects gain with master 0.9")
                ui_text("master_volume", "90%")
                saved({"master_volume": 0.9})
                press("arrow_right")
                close(self.audio.music_gain, 0.7, "Music gain with master 1.0")
                close(self.audio.effects_gain, 0.8, "Effects gain with master 1.0")
                ui_text("master_volume", "100%")
                saved({"master_volume": 1.0})

                press("arrow_down")
                press("arrow_left")
                close(self.settings.music_volume, 0.6, "Music volume setting")
                close(self.audio.music_gain, 0.6, "Music gain with music 0.6")
                ui_text("music_volume", "60%")
                saved({"music_volume": 0.6})
                press("arrow_right")
                close(self.audio.music_gain, 0.7, "Music gain with music 0.7")
                ui_text("music_volume", "70%")

                press("arrow_down")
                press("arrow_left")
                close(self.settings.effects_volume, 0.7, "Effects volume setting")
                close(self.audio.effects_gain, 0.7, "Effects gain with effects 0.7")
                ui_text("effects_volume", "70%")
                saved({"effects_volume": 0.7})
                press("arrow_right")
                close(self.audio.effects_gain, 0.8, "Effects gain with effects 0.8")
                ui_text("effects_volume", "80%")

                # Back returns to the main menu, then Play starts the game.
                press("arrow_down")
                press("enter")
                if self.shell.state != MENU or self.menus.visible != MENU:
                    raise RuntimeError("Back did not return to the main menu")
                press("enter")
                if self.shell.state != PLAYING or self.menus.visible is not None:
                    raise RuntimeError("Play did not start the game and hide the menus")

                # Escape pauses; the paused game loop does not step physics or traffic.
                self._on_escape()
                if self.shell.state != PAUSED or self.menus.visible != PAUSED:
                    raise RuntimeError("Escape did not pause the game and show the pause menu")

                class DummyTask:
                    cont = True

                self._accumulator = 0.123
                before = self.car.get_state().position
                result = self._update(DummyTask())
                if result is not True or self._accumulator != 0.123:
                    raise RuntimeError("The game loop ran while the game was paused")
                if (self.car.get_state().position - before).length() > 1e-9:
                    raise RuntimeError("The car moved while the game was paused")

                # Pause -> Settings -> Esc -> Pause -> Esc -> Playing.
                press("arrow_down")
                press("enter")
                if self.shell.state != SETTINGS or self.menus.visible != SETTINGS:
                    raise RuntimeError("Pause menu did not open settings")
                self._on_escape()
                if self.shell.state != PAUSED or self.menus.visible != PAUSED:
                    raise RuntimeError("Escape in settings did not return to the pause menu")
                self._on_escape()
                if self.shell.state != PLAYING or self.menus.visible is not None:
                    raise RuntimeError("Escape in the pause menu did not resume the game")

                # Pause -> Main Menu, then Play again.
                self._on_escape()
                press("arrow_down")
                press("arrow_down")
                press("enter")
                if self.shell.state != MENU or self.menus.visible != MENU:
                    raise RuntimeError("Pause menu did not return to the main menu")
                press("enter")
                if self.shell.state != PLAYING or self.menus.visible is not None:
                    raise RuntimeError("Play did not restart the game from the main menu")
                self._on_escape()
                self._on_escape()
            finally:
                set_live_settings(original)
                self._settings_file = saved_path
                self.shell = Shell(MENU)
                self.menus.hide_all()
                self.hud.set_visible(True)
                self._apply_draw_distance()
                self._apply_audio_volumes()
                self._apply_fps_cap()
                self.streaming.preload(self.car.get_state().position)
                self.traffic.preload(
                    self.car.get_state().position, self.streaming.loaded_coords()
                )
                self.input.clear()

        self._shell_test_info = {
            "settings_fields_round_tripped": len(fields(Settings)),
            "display_modes_checked": 3,
            "settings_rows_checked": 7,
            "shell_states_checked": 4,
            "audio_sounds_loaded": self.audio.loaded,
        }

    def _run_audio_hud_self_test(self) -> None:
        """Check engine pitch and gain, speed readout, minimap dots, and engine on pause."""
        # 1) Engine targets: idle and full values, and the rise with speed or throttle.
        idle_rate, idle_level = engine_target(0.0, 0.0)
        full_rate, full_level = engine_target(1.0, 1.0)
        if abs(idle_rate - ENGINE_IDLE_RATE) > 1e-9 or abs(idle_level - ENGINE_IDLE_LEVEL) > 1e-9:
            raise RuntimeError(f"Engine idle target is wrong: {idle_rate}, {idle_level}")
        if abs(full_rate - ENGINE_MAX_RATE) > 1e-9 or abs(full_level - 1.0) > 1e-9:
            raise RuntimeError(f"Engine full target is wrong: {full_rate}, {full_level}")
        rev_rate, rev_level = engine_target(0.0, 1.0)
        speed_rate, speed_level = engine_target(1.0, 0.0)
        if not (idle_rate < rev_rate < full_rate and idle_rate < speed_rate < full_rate):
            raise RuntimeError("Engine pitch does not rise with throttle and speed")
        if not (idle_level < rev_level <= full_level and idle_level < speed_level <= full_level):
            raise RuntimeError("Engine volume does not rise with throttle and speed")

        # 2) Engine handle with fake sounds: loop once, play rate, gain, volume settings.
        class FakeEngineSound:
            def __init__(self, path):
                self.path = path
                self.volume = 1.0
                self.rate = 1.0
                self.loop = False
                self.plays = 0
                self.stops = 0

            def setVolume(self, value):
                self.volume = value

            def setPlayRate(self, value):
                self.rate = value

            def setLoop(self, value):
                self.loop = bool(value)

            def play(self):
                self.plays += 1

            def stop(self):
                self.stops += 1

        class FakeLoader:
            def __init__(self):
                self.sounds = []

            def loadSfx(self, path):
                sound = FakeEngineSound(path)
                self.sounds.append(sound)
                return sound

        loader = FakeLoader()
        manager = AudioManager(
            loader, master_volume=1.0, music_volume=0.7, effects_volume=0.8
        )
        if manager.loaded != 3 or not manager.engine.loaded:
            raise RuntimeError(f"Engine sound did not load: {manager.loaded} sounds")
        fake_engine = loader.sounds[2]
        if not fake_engine.path.endswith("engine_loop.wav"):
            raise RuntimeError("Audio manager loaded the wrong engine file")
        if fake_engine.plays != 0:
            raise RuntimeError("Engine sound started before the drive")
        manager.start_engine()
        manager.start_engine()
        if fake_engine.plays != 1 or not fake_engine.loop:
            raise RuntimeError("Engine did not start once as a loop")
        if (
            abs(fake_engine.rate - ENGINE_IDLE_RATE) > 1e-6
            or abs(fake_engine.volume - round(0.8 * ENGINE_IDLE_LEVEL, 4)) > 1e-6
        ):
            raise RuntimeError(
                f"Engine idle rate or volume is wrong: {fake_engine.rate}, {fake_engine.volume}"
            )
        max_speed = self.car.tuning.max_speed_ms
        before_rate = fake_engine.rate
        before_volume = fake_engine.volume
        for _ in range(120):
            manager.update_engine(max_speed * 0.5, 1.0, 1.0 / 60.0, max_speed)
        target_rate, target_level = engine_target(0.5, 1.0)
        if abs(fake_engine.rate - target_rate) > 0.01:
            raise RuntimeError(
                f"Engine rate did not follow half speed and full throttle: {fake_engine.rate} vs {target_rate}"
            )
        if abs(fake_engine.volume - round(0.8 * target_level, 4)) > 1e-3:
            raise RuntimeError(f"Engine volume did not follow the load: {fake_engine.volume}")
        if not (fake_engine.rate > before_rate and fake_engine.volume > before_volume):
            raise RuntimeError("Engine pitch and volume did not rise while driving")
        manager.apply_volumes(0.5, 0.7, 0.8)
        expected = round(0.4 * manager.engine.level, 4)
        if abs(fake_engine.volume - expected) > 1e-6:
            raise RuntimeError("Effects volume setting did not reach the engine")
        manager.apply_volumes(0.0, 1.0, 1.0)
        if fake_engine.volume != 0.0:
            raise RuntimeError("Master volume 0 did not mute the engine")
        manager.apply_volumes(1.0, 0.7, 0.8)
        manager.update_engine(0.0, 0.0, 10.0, max_speed)
        if (
            abs(fake_engine.rate - ENGINE_IDLE_RATE) > 0.01
            or abs(fake_engine.volume - round(0.8 * ENGINE_IDLE_LEVEL, 4)) > 1e-3
        ):
            raise RuntimeError("Engine did not fall back to idle at rest")
        manager.stop_engine()
        manager.stop_engine()
        if fake_engine.stops != 1 or manager.engine.playing:
            raise RuntimeError("Engine did not stop cleanly")
        manager.start_engine()
        manager.shutdown()
        if fake_engine.stops != 2:
            raise RuntimeError("Audio shutdown did not stop the engine")

        # The real (silent backend) engine handle also accepts play rate changes.
        if self.audio.loaded != 3 or not self.audio.engine.loaded:
            raise RuntimeError(
                f"Engine audio file did not load in the game: {self.audio.loaded} sounds"
            )
        self.audio.start_engine()
        self.audio.update_engine(max_speed * 0.5, 1.0, 0.1, max_speed)
        self.audio.stop_engine()

        # 3) Speed readout and minimap: player dot, road grid, heading, traffic dots.
        hud = self.hud
        hud.set_visible(True)
        minimap = hud.minimap
        if minimap.root.isHidden():
            raise RuntimeError("The minimap is hidden while the HUD is shown")
        hud.set_speed(10.0)
        if hud.speed_text.getText() != "36 km/h":
            raise RuntimeError(f"Speed readout is wrong: {hud.speed_text.getText()!r}")
        hud.set_map((0.0, 0.0, 0.82), 0.0, [])
        if abs(minimap.player_marker.getX()) > 1e-9 or abs(minimap.player_marker.getZ()) > 1e-9:
            raise RuntimeError("The player map dot is not at the map centre")
        if abs(minimap.player_marker.getR()) > 1e-6:
            raise RuntimeError("The player map dot turned when the car heading was 0")
        expected_roads = sorted(round(k * 100.0 * MAP_SCALE, 4) for k in (-1, 0, 1))
        for lines, axis in ((minimap.vertical_lines, "x"), (minimap.horizontal_lines, "z")):
            shown = sorted(
                round(line.getX() if axis == "x" else line.getZ(), 4)
                for line in lines
                if not line.isHidden()
            )
            if shown != expected_roads:
                raise RuntimeError(f"Minimap road lines at the origin are wrong: {shown}")
        if minimap.traffic_dots[0].isHidden() is False:
            raise RuntimeError("A traffic dot shows with no traffic cars")

        hud.set_map((53.0, -27.0, 0.82), 90.0, [])
        if abs(minimap.player_marker.getR() + 90.0) > 1e-6:
            raise RuntimeError("The player map dot did not turn to heading 90")
        shown_vertical = sorted(
            round(line.getX(), 4) for line in minimap.vertical_lines if not line.isHidden()
        )
        expected_vertical = sorted(round(k * MAP_SCALE, 4) for k in (-53.0, 47.0))
        if shown_vertical != expected_vertical:
            raise RuntimeError(f"Minimap vertical roads moved wrongly: {shown_vertical}")
        shown_horizontal = sorted(
            round(line.getZ(), 4) for line in minimap.horizontal_lines if not line.isHidden()
        )
        expected_horizontal = sorted(round(k * MAP_SCALE, 4) for k in (-73.0, 27.0))
        if shown_horizontal != expected_horizontal:
            raise RuntimeError(f"Minimap horizontal roads moved wrongly: {shown_horizontal}")

        class DotCar:
            def __init__(self, x, y):
                self.x = x
                self.y = y

        hud.set_map(
            (53.0, -27.0, 0.82),
            0.0,
            [DotCar(103.0, -27.0), DotCar(300.0, -27.0), DotCar(53.0, -67.0)]
            + [DotCar(53.0, -27.0)] * 20,
        )
        dots = minimap.traffic_dots
        if len(dots) != 12:
            raise RuntimeError(f"Minimap traffic dot count is wrong: {len(dots)}")
        if dots[0].isHidden() or abs(dots[0].getX() - 50.0 * MAP_SCALE) > 1e-6:
            raise RuntimeError("A traffic dot near the car is missing or misplaced")
        if not dots[1].isHidden():
            raise RuntimeError("A traffic dot far from the car is still shown")
        if dots[2].isHidden() or abs(dots[2].getZ() + 40.0 * MAP_SCALE) > 1e-6:
            raise RuntimeError("A traffic dot south of the car is missing or misplaced")
        hud.set_map((53.0, -27.0, 0.82), 0.0, [DotCar(53.0, -27.0)])
        if not dots[1].isHidden():
            raise RuntimeError("An unused traffic dot stayed on the map")

        # 4) Play/pause flow: the engine and HUD follow the shell state.
        self.shell = Shell(MENU)
        self.menus.show(MENU)
        self.input.clear()
        self.audio.stop_engine()
        self.menus.main_screen.rows[0].button["command"]()  # Play
        if self.shell.state != PLAYING or self.menus.visible is not None:
            raise RuntimeError("Play did not start the drive for the audio check")
        if not self.audio.engine.playing:
            raise RuntimeError("The engine did not start when the drive started")
        if minimap.root.isHidden():
            raise RuntimeError("The minimap stayed hidden after Play")
        idle_volume = self.audio.engine.level
        before_rate = self.audio.engine.rate
        self._update_feedback(
            0.1, CarInputs(throttle=1.0), self.car.get_state(), self.streaming.stats
        )
        if not self.audio.engine.rate > before_rate:
            raise RuntimeError("The engine pitch did not rise with throttle in the game loop")
        if not self.audio.engine.level > idle_volume:
            raise RuntimeError("The engine volume did not rise with throttle in the game loop")
        self._on_escape()
        if self.shell.state != PAUSED or self.audio.engine.playing:
            raise RuntimeError("The engine kept playing while paused")
        if not minimap.root.isHidden():
            raise RuntimeError("The minimap stayed visible while paused")
        self._on_escape()
        if self.shell.state != PLAYING or not self.audio.engine.playing:
            raise RuntimeError("The engine did not resume with the game")
        self._on_escape()
        self.menus.pause_screen.rows[2].button["command"]()  # Main Menu
        if self.shell.state != MENU or self.audio.engine.playing:
            raise RuntimeError("The engine kept playing in the main menu")
        self.menus.hide_all()
        self.hud.set_visible(True)
        self.input.clear()

        self._audio_hud_test_info = {
            "engine_rate_idle": round(ENGINE_IDLE_RATE, 3),
            "engine_rate_full": round(ENGINE_MAX_RATE, 3),
            "engine_sounds_loaded": self.audio.loaded,
            "map_range_m": MAP_RANGE,
            "road_lines": len(minimap.vertical_lines) + len(minimap.horizontal_lines),
            "traffic_dots": len(dots),
        }

    def start_benchmark(self, seconds: float, out_path: Path | None = None) -> None:
        """Measure frame times for `seconds` (after a warm-up), save the result, then quit."""
        clock = ClockObject.getGlobalClock()
        path = out_path or (settings_path().parent / "benchmark.json")
        state = {"warmup": 0.0, "elapsed": 0.0, "frames": []}

        def _task(task):
            dt = clock.getDt()
            if state["warmup"] < BENCHMARK_WARMUP_SECONDS:
                state["warmup"] += dt
                return task.cont
            state["frames"].append(dt)
            state["elapsed"] += dt
            if state["elapsed"] >= seconds:
                result = self._benchmark_result(state["frames"])
                result["out_path"] = str(path)
                try:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
                except OSError as exc:
                    result["save_error"] = str(exc)
                print(json.dumps(result, indent=2))
                self.userExit()
            return task.cont

        self.taskMgr.add(_task, "benchmark")

    def _benchmark_result(self, frames: list[float]) -> dict:
        ms = [dt * 1000.0 for dt in frames]
        if not ms:
            return {"error": "no frames measured"}
        return {
            "version": __version__,
            "window": [self.settings.width, self.settings.height],
            "display_mode": self.settings.display_mode,
            "fps_cap": self.settings.fps_cap,
            "draw_distance": self.settings.draw_distance,
            "frames": len(ms),
            "avg_frame_ms": round(statistics.fmean(ms), 3),
            "median_frame_ms": round(statistics.median(ms), 3),
            "min_frame_ms": round(min(ms), 3),
            "max_frame_ms": round(max(ms), 3),
            "avg_fps": round(1000.0 / statistics.fmean(ms), 1),
            "scene_triangles": self.scene.triangles,
            "chunks_loaded": self.streaming.stats.loaded,
            "buildings_loaded": self.streaming.stats.buildings,
            "traffic_cars": len(self.traffic.cars),
            "streaming_update_max_ms": round(self.streaming.max_update_ms, 3),
            "traffic_update_max_ms": round(self.traffic.max_update_ms, 3),
        }


def run(self_test: bool = False, benchmark: float = 0.0, benchmark_out: Path | None = None) -> int:
    """Start the application and return a process exit code."""
    if self_test:
        # The self-test has no window and needs no sound device.
        loadPrcFileData("", "audio-library-name null\n")
    app = GameApp(
        load_settings(), self_test=self_test, start_in_game=benchmark > 0
    )
    if self_test:
        try:
            app.taskMgr.step()
        finally:
            app.destroy()
        return 0
    if benchmark > 0:
        app.start_benchmark(benchmark, out_path=benchmark_out)
    app.run()
    return 0
