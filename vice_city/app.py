"""Application shell for version 1.0: city, driving, missions, radio, and menus."""

from __future__ import annotations

import json
import math
import random
import statistics
import tempfile
import time
from dataclasses import fields, replace
from pathlib import Path

from direct.showbase.ShowBase import ShowBase
from panda3d.core import ClockObject, PGFrameStyle, Vec3, WindowProperties, loadPrcFileData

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
from .missions.delivery import (
    DROPOFF,
    FIRST_MAX_DISTANCE,
    FIRST_MIN_DISTANCE,
    IDLE,
    LEG_MAX_DISTANCE,
    LEG_MIN_DISTANCE,
    MAX_TIME_LIMIT,
    MIN_TIME_LIMIT,
    PICKUP,
    TARGET_RADIUS,
    DeliveryRun,
    reward_for_leg,
    sample_road_target,
    time_limit_for_distance,
)
from .paths import asset_path
from .pedestrians.sidewalk import (
    LOOP_LENGTH,
    PATH_INSET,
    SIDE_LENGTH,
    SIDEWALK_HEIGHT,
    on_sidewalk,
    sidewalk_pose,
)
from .pedestrians.system import (
    MAX_PEDESTRIANS,
    PEDESTRIAN_DESPAWN_DISTANCE,
    PEDESTRIAN_MAX_SPEED,
    PEDESTRIAN_MIN_SPACING,
    PEDESTRIAN_MIN_SPEED,
    PEDESTRIAN_SPAWN_MAX_DISTANCE,
    PEDESTRIAN_SPAWN_MIN_DISTANCE,
    PEDESTRIAN_TRIANGLES,
    PedestrianSystem,
)
from .pedestrians.walker import HURRY_FACTOR, PAUSE, WALK
from .pedestrians.anim import (
    EFFORT_HURRY,
    EFFORT_WALK,
    advance_phase,
    idle_pose,
    pedestrian_pose,
    stride_length,
    walk_pose,
)
from .pedestrians.rig import PEDESTRIAN_BOXES, PART_NAMES as PEDESTRIAN_PART_NAMES
from .records import MAX_SCORE, Records, load_records, records_path, save_records
from .render import vehicle_mesh
from .render.car_visual import CarVisual
from .render.fps import FpsCounter, add_fps_task
from .render.hud import (
    CONTROLS_LINE,
    PANEL_WIDTH,
    SPEED_PANEL_WIDTH,
    WORST_CASE_FPS,
    WORST_CASE_MISSION,
    Hud,
    text_width,
)
from .render.loading import (
    BAR_FILL_WIDTH,
    INITIAL_LOADING_STAGE,
    LOADING_TIPS,
    TIP_SCALE,
    TITLE_SCALE,
    LoadingScreen,
)
from .render.lighting import (
    FOG_COLOR,
    FRAGMENT_SHADER,
    SHADER_DIR,
    VERTEX_SHADER,
    SceneRenderer,
    detect_gl_version,
    fog_range_for,
    load_scene_shader,
    node_uses_shader,
    renderer_mode_for,
)
from .render.markers import MissionMarker
from .render.minimap import MAP_HALF, MAP_RANGE, MAP_SCALE, TARGET_DOT
from .render.models import build_traffic_car
from .render.scene import build_test_scene, count_triangles
from .render.sky import sky_triangles, sun_world_position
from .settings import (
    DISPLAY_BORDERLESS,
    DISPLAY_FULLSCREEN,
    DISPLAY_WINDOWED,
    GRAPHICS_HIGH,
    GRAPHICS_LOW,
    GRAPHICS_MEDIUM,
    GRAPHICS_ULTRA,
    RENDERER_AUTO,
    RENDERER_CLASSIC,
    RENDERER_SHADER,
    VOLUME_KEYS,
    Settings,
    load_settings,
    lod_radius_for,
    save_settings,
    settings_path,
)
from .shell import (
    LOADING,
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
from .traffic.vehicle_ai import TrafficCar
from .world.city_generator import BLOCK_GAP, CITY_SEED, MAX_HEIGHT, generate_buildings
from .world.lod import LOD_BASE_BOXES, lod_boxes
from .world.streaming import StreamingWorld, lod_ring_coords, lod_view_distance

BENCHMARK_WARMUP_SECONDS = 1.0
MISSION_SEED = 20261119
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
        self._records_file = records_path()
        self._record_error: str | None = None
        self.records = load_records(self._records_file)
        self._mission_rng = random.Random(MISSION_SEED)
        self.mission = DeliveryRun(best_cash=self.records.best_cash)
        self._mission_text_cache = ""
        self._fps_task = None
        self._accumulator = 0.0
        self.shell = Shell(PLAYING if start_in_game else (MENU if self_test else LOADING))
        # Startup loading screen: shown before the heavy build, then finished below.
        self.loading = None
        self.load_time_seconds = 0.0
        self._loading_frame_error = False
        self._loading_started = time.perf_counter()
        if self.shell.state == LOADING:
            self._apply_window_settings()
            self._set_cursor_hidden(False)
            self.loading = LoadingScreen(self)
            self._pump_frame()
            self._set_loading_stage("Lighting the city", 0.08)
        # Pick shader or classic mode before the scene is built; the sky turns the shader off on itself.
        self.renderer = SceneRenderer(
            self.render, self.settings.renderer, gl_version=detect_gl_version(self)
        )

        self.car = BulletCar(self.render)
        self.scene = build_test_scene(self)
        self.car_visual = CarVisual(
            self.scene.car_model, wheel_radius=self.car.tuning.wheel_radius
        )
        self.scene.car_model.reparentTo(self.car.chassis)
        self.scene.car_model.setPos(0.0, 0.0, -self.car.tuning.rest_height)
        self._set_loading_stage("Loading city blocks", 0.22)
        self.streaming = StreamingWorld(
            self.render,
            self.car.world,
            view_distance=float(self.settings.draw_distance),
            lod_radius=lod_radius_for(self.settings.graphics_detail),
        )
        self.streaming.preload(self.car.get_state().position)
        # Fog stays see-through up to the far edge of the LOD ring, so far tiles fade into the horizon.
        self.renderer.set_fog_range(
            self.settings.draw_distance, self.streaming.lod_view_distance or None
        )
        self._set_loading_stage("Building the distant skyline", 0.48)
        self.streaming.preload_lod(self.car.get_state().position)
        self._set_loading_stage("Filling the streets", 0.78)
        self.traffic = TrafficSystem(self.render)
        self.traffic.preload(self.car.get_state().position, self.streaming.loaded_coords())
        self.pedestrians = PedestrianSystem(self.render)
        self.pedestrians.preload(self.car.get_state().position, self.streaming.loaded_coords())
        self._set_loading_stage("Preparing audio and menus", 0.92)
        self.audio = AudioManager(
            self.loader,
            master_volume=self.settings.master_volume,
            music_volume=self.settings.music_volume,
            effects_volume=self.settings.effects_volume,
        )

        self.hud = Hud(self)
        self.mission_marker = MissionMarker(self)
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

        if self.loading is not None:
            # Put the loading screen above the HUD, show 100%, then open the main menu.
            self.hud.set_visible(False)
            self.loading.bring_to_front()
            self.loading.set_progress(1.0, "Ready to drive")
            self._pump_frame()
            self.load_time_seconds = time.perf_counter() - self._loading_started
            self.shell.finish_loading()
            self.loading.hide()

        self._apply_window_settings()
        self._apply_fps_cap()
        self._apply_audio_volumes()
        self.hud.set_world_stats(self.streaming.stats)
        self.hud.set_traffic_count(self.traffic.stats.cars)
        self.hud.set_pedestrian_count(len(self.pedestrians.pedestrians))
        self.hud.set_radio_text(self._radio_text())
        self._refresh_mission_text()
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
        loading = getattr(self, "loading", None)
        if loading is not None:
            loading.destroy()
        menus = getattr(self, "menus", None)
        if menus is not None:
            menus.destroy()
        traffic = getattr(self, "traffic", None)
        if traffic is not None:
            traffic.shutdown()
        pedestrians = getattr(self, "pedestrians", None)
        if pedestrians is not None:
            pedestrians.shutdown()
        marker = getattr(self, "mission_marker", None)
        if marker is not None:
            marker.destroy()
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

    # -- loading screen ----------------------------------------------------

    def _set_loading_stage(self, stage: str, fraction: float) -> None:
        """Update the startup loading screen and draw one frame."""
        if self.loading is None:
            return
        self.loading.set_progress(fraction, stage)
        self._pump_frame()

    def _pump_frame(self) -> None:
        """Draw one frame during startup so the loading screen is on screen."""
        if self._self_test or self.win is None or self.graphicsEngine is None:
            return
        if self._loading_frame_error:
            return
        try:
            self.graphicsEngine.renderFrame()
        except Exception as exc:  # keep the game startable if a driver refuses early frames
            self._loading_frame_error = True
            print(f"Warning: could not draw the loading screen frame: {exc}")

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
        """Apply draw distance, graphics detail (LOD ring radius), and the matching fog range."""
        self.streaming.view_distance = float(self.settings.draw_distance)
        self.streaming.set_lod_radius(lod_radius_for(self.settings.graphics_detail))
        self._apply_fog_range()

    def _apply_fog_range(self) -> None:
        """Set fog start/end from the draw distance and the current LOD ring reach."""
        self.renderer.set_fog_range(
            self.settings.draw_distance, self.streaming.lod_view_distance or None
        )

    def _apply_renderer(self) -> None:
        """Re-apply the renderer setting (shader or classic) and keep the current fog range."""
        self.renderer.set_requested(self.settings.renderer, detect_gl_version(self))
        self._apply_fog_range()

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
        if any(key in changes for key in ("draw_distance", "graphics_detail")):
            self._apply_draw_distance()
        if "renderer" in changes:
            self._apply_renderer()
        if any(key in changes for key in VOLUME_KEYS):
            self._apply_audio_volumes()
        if any(key in changes for key in ("draw_distance", "graphics_detail")):
            # Apply culling and the LOD ring now, so the world behind a menu changes at once.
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
        self.accept("m", self._on_mission_key)
        self.accept("n", self._on_next_station)
        for key in ("arrow_up", "arrow_down", "arrow_left", "arrow_right", "enter", "space"):
            self.accept(key, self._on_ui_key, [key])

    def _on_ui_key(self, key: str) -> None:
        if self.shell.state == PLAYING:
            return
        self.menus.handle_key(key)

    def _on_escape(self) -> None:
        state = self.shell.state
        if state == LOADING:
            return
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
        self.mission_marker.set_enabled(False)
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
        self.mission_marker.set_enabled(True)
        self._apply_mission_marker()
        self.hud.set_radio_text(self._radio_text())
        self._refresh_mission_text()

    # -- missions, radio, and records --------------------------------------

    def _radio_text(self) -> str:
        return f"Radio: {self.audio.station_name}  (N: next station)"

    def _mission_text(self) -> str:
        mission = self.mission
        best = max(mission.best_cash, self.records.best_cash)
        if mission.active:
            verb = "pick up" if mission.state == PICKUP else "drop off"
            return (
                f"Delivery: {verb}   Time: {mission.time_left:.0f} s   "
                f"Cash: ${mission.cash}   Best: ${best}"
            )
        if mission.last_result == "timeout":
            return (
                f"Delivery: time up (made {mission.deliveries}, ${mission.cash}) "
                f"- M: start   Best: ${best}"
            )
        return f"Delivery: press M to start   Best: ${best}"

    def _refresh_mission_text(self) -> None:
        text = self._mission_text()
        if text != self._mission_text_cache:
            self._mission_text_cache = text
            self.hud.set_mission_text(text)

    def _apply_mission_marker(self) -> None:
        if self.mission.active:
            self.mission_marker.show_target(
                self.mission.x, self.mission.y, self.mission.state
            )
        else:
            self.mission_marker.clear()

    def _save_records(self) -> None:
        self._record_error = None
        try:
            save_records(self.records, self._records_file)
        except OSError as exc:
            self._record_error = str(exc)
            print(f"Warning: could not save records: {exc}")

    def _on_mission_key(self) -> None:
        """M starts or cancels a delivery run while driving."""
        if self.shell.state != PLAYING:
            return
        if self.mission.active:
            self.mission.cancel()
            self.audio.play_effect("click")
        elif self.mission.start(self.car.get_state().position, self._mission_rng):
            self.audio.play_effect("click")
        self._apply_mission_marker()
        self._refresh_mission_text()

    def _on_next_station(self) -> None:
        """N switches the radio to the next station."""
        self.audio.next_station()
        self.hud.set_radio_text(self._radio_text())

    def _update_mission(self, dt: float, position) -> None:
        """Tick the delivery timer and target, save best cash, and animate the marker."""
        if self.mission.active:
            event = self.mission.update(dt, position, self._mission_rng)
            if event in ("picked_up", "delivered"):
                self.audio.play_effect("chime")
            if event is not None:
                self._apply_mission_marker()
            if event == "delivered" and self.mission.cash > self.records.best_cash:
                self.records.best_cash = self.mission.cash
                self.records.best_deliveries = max(
                    self.records.best_deliveries, self.mission.deliveries
                )
                self.mission.best_cash = self.records.best_cash
                self._save_records()
        self._refresh_mission_text()
        self.mission_marker.update(dt)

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
        self.car_visual.update(dt, state.speed_ms, self.car.steer_angle)
        self.renderer.update(self.cam.getPos(self.render))
        stats = self.streaming.update(state.position)
        self.traffic.update(dt, state.position, self.streaming.loaded_coords())
        self.pedestrians.update(
            dt, state.position, self.streaming.loaded_coords(), car_speed=state.speed_ms
        )
        self._update_mission(dt, state.position)
        self._update_feedback(dt, inputs, state, stats)
        return task.cont

    def _update_feedback(self, dt, inputs, state, stats) -> None:
        """Update the speed readout, engine sound, and minimap for this frame."""
        self.hud.set_speed(state.speed_ms)
        self.audio.update_engine(
            state.speed_ms, inputs.throttle, dt, self.car.tuning.max_speed_ms
        )
        heading = math.degrees(math.atan2(-state.forward.x, state.forward.y))
        target = (
            (self.mission.x, self.mission.y, self.mission.state)
            if self.mission.active
            else None
        )
        self.hud.set_map(
            state.position,
            heading,
            self.traffic.cars,
            self.pedestrians.pedestrians,
            target,
        )
        self.hud.set_world_stats(stats)
        self.hud.set_traffic_count(self.traffic.stats.cars)
        self.hud.set_pedestrian_count(len(self.pedestrians.pedestrians))

    def _reset_car(self) -> None:
        self.car.reset()
        self.car_visual.reset()
        self._accumulator = 0.0
        self.follow_camera.snap()
        self.audio.update_engine(0.0, 0.0, 0.0, self.car.tuning.max_speed_ms)
        position = self.car.get_state().position
        self.streaming.preload(position)
        self.streaming.preload_lod(position, timeout=2.0)
        self.traffic.preload(position, self.streaming.loaded_coords())
        self.pedestrians.preload(position, self.streaming.loaded_coords())

    # -- checks and benchmark ---------------------------------------------

    def _run_self_test(self) -> None:
        """Headless checks for rendering, models, animation, the city, driving, and the shell."""
        self._run_render_self_test()
        self._run_procedural_self_test()
        self._run_streaming_self_test()
        self._run_world_lod_self_test()
        self._run_long_drive_self_test()
        self._run_traffic_self_test()
        self._run_pedestrian_self_test()
        self._run_physics_self_test()
        self._run_shell_self_test()
        self._run_audio_hud_self_test()
        self._run_ui_self_test()
        self._run_mission_self_test()

    def _run_render_self_test(self) -> None:
        """Check renderer choice, shader files, sky, classic fog, car model, and car animation."""
        # 1) Renderer choice: auto uses the shader only on OpenGL 2.1 or newer.
        cases = (
            ((RENDERER_AUTO, 1, 4), RENDERER_CLASSIC),
            ((RENDERER_AUTO, 2, 0), RENDERER_CLASSIC),
            ((RENDERER_AUTO, 2, 1), RENDERER_SHADER),
            ((RENDERER_AUTO, 3, 3), RENDERER_SHADER),
            ((RENDERER_AUTO, 4, 6), RENDERER_SHADER),
            ((RENDERER_AUTO, 0, 0), RENDERER_CLASSIC),
            ((RENDERER_CLASSIC, 4, 6), RENDERER_CLASSIC),
            ((RENDERER_SHADER, 2, 1), RENDERER_SHADER),
            ((RENDERER_SHADER, 1, 5), RENDERER_CLASSIC),
            ((RENDERER_SHADER, 0, 0), RENDERER_SHADER),
            (("weird", 3, 3), RENDERER_SHADER),
            (("weird", 1, 4), RENDERER_CLASSIC),
        )
        for (requested, major, minor), expected in cases:
            got = renderer_mode_for(requested, major, minor)
            if got != expected:
                raise RuntimeError(
                    f"Renderer choice for {requested!r} on GL {major}.{minor} is {got!r}, "
                    f"expected {expected!r}"
                )

        # 2) Shader files: GLSL 1.20 (OpenGL 2.1), vertex colours only, no textures or PBR.
        vert_path = SHADER_DIR / VERTEX_SHADER
        frag_path = SHADER_DIR / FRAGMENT_SHADER
        vert_text = vert_path.read_text(encoding="utf-8")
        frag_text = frag_path.read_text(encoding="utf-8")
        for token in (
            "#version 120",
            "p3d_ModelViewProjectionMatrix",
            "p3d_ModelMatrix",
            "p3d_Vertex",
            "p3d_Normal",
            "p3d_Color",
            "p3d_ColorScale",
        ):
            if token not in vert_text:
                raise RuntimeError(f"Vertex shader is missing {token}")
        for token in (
            "#version 120",
            "uniform vec3 sun_dir",
            "uniform vec3 sun_color",
            "uniform vec3 ambient_color",
            "uniform vec3 rim_color",
            "uniform vec3 fog_color",
            "uniform vec3 camera_pos",
            "uniform float fog_near",
            "uniform float fog_far",
            "uniform float spec_strength",
            "gl_FragColor",
        ):
            if token not in frag_text:
                raise RuntimeError(f"Fragment shader is missing {token}")
        for token in ("sampler", "p3d_Texture", "p3d_Material", "p3d_LightSource"):
            if token in vert_text or token in frag_text:
                raise RuntimeError(f"Scene shader should not need {token}")
        shader = load_scene_shader()
        if shader.getErrorFlag():
            raise RuntimeError("The scene shader files did not load as a shader")
        for paths in (
            (vert_path.parent / "missing.vert.glsl", frag_path),
            (vert_path, vert_path.parent / "missing.frag.glsl"),
        ):
            try:
                load_scene_shader(*paths)
            except FileNotFoundError:
                pass
            else:
                raise RuntimeError("A missing shader file did not raise an error")

        # 2b) Fallback: if a requested shader cannot load, the renderer drops to classic lights + fog.
        probe_root = self.render.attachNewNode("render_fallback_probe")
        try:
            def broken_loader():
                raise OSError("probe: missing shader")

            broken = SceneRenderer(probe_root, RENDERER_SHADER, (3, 3), shader_loader=broken_loader)
            if broken.mode != RENDERER_CLASSIC or not broken.fallback_reason:
                raise RuntimeError(
                    f"Broken shader did not fall back to classic: {broken.mode} {broken.fallback_reason!r}"
                )
            if broken.shader is not None or node_uses_shader(probe_root):
                raise RuntimeError("Fallback renderer kept a shader object")
            if probe_root.getFog() is None or broken.fog is None:
                raise RuntimeError("Fallback renderer did not set classic fog")
            probe_root.clearFog()
        finally:
            probe_root.removeNode()

        # 3) No window (self-test): auto mode is classic with fixed-function fog and no shader.
        r = self.renderer
        if r.mode != RENDERER_CLASSIC or r.fallback_reason:
            raise RuntimeError(f"Headless auto renderer is wrong: {r.mode} {r.fallback_reason!r}")
        if node_uses_shader(self.scene.ground) or node_uses_shader(self.scene.car_model):
            raise RuntimeError("Classic mode still draws scene objects with a shader")
        if r.fog is None or self.render.getFog() is None:
            raise RuntimeError("Classic mode has no scene fog")
        if any(abs(a - b) > 1e-6 for a, b in zip(r.fog.getColor(), FOG_COLOR)):
            raise RuntimeError("Classic fog color does not match the horizon color")
        # Fog helper: opaque at the draw distance, or at the LOD ring edge when the ring is on.
        for draw, lod, expected in (
            (200.0, None, (70.0, 200.0)),
            (100.0, 300.0, (35.0, 300.0)),
            (200.0, 400.0, (70.0, 400.0)),
            (60.0, None, (25.0, 60.0)),
        ):
            if fog_range_for(draw, lod) != expected:
                raise RuntimeError(
                    f"fog_range_for({draw}, {lod}) = {fog_range_for(draw, lod)}, expected {expected}"
                )
        expected_lod = self.streaming.lod_view_distance or None
        if expected_lod != 400.0 or r.lod_distance != 400.0:
            raise RuntimeError(
                f"Default graphics detail LOD fog is wrong: {r.lod_distance}, expected 400.0"
            )
        near, far = fog_range_for(self.settings.draw_distance, expected_lod)
        if (
            abs(r.fog.getLinearOnsetPoint()[1] - near) > 1e-4
            or abs(r.fog.getLinearOpaquePoint()[1] - far) > 1e-4
        ):
            raise RuntimeError("Classic fog range does not follow the draw distance and LOD ring")
        sky_tris = count_triangles(self.scene.sky)
        if sky_tris != len(sky_triangles()) or sky_tris < 250:
            raise RuntimeError(f"Sky mesh triangle count is wrong: {sky_tris}")
        if node_uses_shader(self.scene.sky):
            raise RuntimeError("The sky dome should never use the scene shader")
        sun = sun_world_position(1000.0)
        if not (100.0 < sun[2] < 500.0):
            raise RuntimeError(f"Sun direction is not low in the sky: {sun}")

        # 4) Shader mode without a window: shader goes on scene nodes, not on the sky; fog is off.
        r.set_requested(RENDERER_SHADER, (0, 0))
        if r.mode != RENDERER_SHADER or r.shader is None:
            raise RuntimeError("Forcing shader mode did not load the scene shader")
        if not node_uses_shader(self.scene.ground) or not node_uses_shader(self.scene.car_model):
            raise RuntimeError("Shader mode did not reach the scene meshes")
        if node_uses_shader(self.scene.sky):
            raise RuntimeError("The sky dome received the scene shader")
        if self.render.getFog() is not None:
            raise RuntimeError("Fixed-function fog stayed on in shader mode")
        r.set_fog_range(300.0, 500.0)
        if r.draw_distance != 300.0 or r.fog_far != 500.0 or abs(r.fog_near - 105.0) > 1e-9:
            raise RuntimeError(
                f"Fog range was not updated in shader mode: {r.fog_near}, {r.fog_far}"
            )
        r.update((1.0, 2.0, 3.0))
        for name in (
            "camera_pos",
            "sun_dir",
            "sun_color",
            "ambient_color",
            "rim_color",
            "fog_color",
            "fog_near",
            "fog_far",
            "spec_strength",
        ):
            if self.render.getShaderInput(name) is None:
                raise RuntimeError(f"Shader input {name} was not set")
        # Back to the saved renderer setting for the remaining checks and the running game.
        r.set_requested(self.settings.renderer, detect_gl_version(self))
        r.set_fog_range(self.settings.draw_distance, self.streaming.lod_view_distance or None)
        if abs(r.fog_far - 400.0) > 1e-9 or r.lod_distance != 400.0:
            raise RuntimeError(f"Fog range was not restored to the LOD ring reach: {r.fog_far}")
        if r.mode != RENDERER_CLASSIC or node_uses_shader(self.scene.ground):
            raise RuntimeError("Renderer did not return to classic mode after the shader check")
        if self.render.getFog() is None:
            raise RuntimeError("Classic fog did not come back after the shader check")

        # 5) Player car model and animation.
        car = self.scene.car_model
        parts = vehicle_mesh.build_player_car_parts()
        car_tris = count_triangles(car)
        if car_tris != parts["triangles"] or car_tris < 1000:
            raise RuntimeError(f"Car model has {car_tris} triangles, expected {parts['triangles']}")
        if len(self.car_visual.wheels) != 4 or self.car_visual.body_pivot is None:
            raise RuntimeError(
                f"Car model nodes are incomplete: {sorted(self.car_visual.wheels)}"
            )
        for name, center in vehicle_mesh.PLAYER_WHEEL_CENTERS:
            wheel = self.car_visual.wheels[name]
            if (wheel.getPos() - Vec3(*center)).length() > 1e-4:
                raise RuntimeError(f"Car wheel {name} is not at its hub center")
        if abs(vehicle_mesh.PLAYER_WHEEL_CENTERS[0][1][2] - self.car.tuning.wheel_radius) > 1e-9:
            raise RuntimeError("Car wheel centers do not sit on the ground")
        cv = self.car_visual
        cv.reset()
        cv.update(0.1, 20.0, 0.4)
        expected_steer = -math.degrees(0.4)
        expected_spin = (-math.degrees(20.0 * 0.1 / self.car.tuning.wheel_radius)) % 360.0
        if abs(cv.steering_deg - expected_steer) > 1e-6 or abs(cv.spin_deg - expected_spin) > 1e-6:
            raise RuntimeError(
                f"Car wheel animation values are wrong: steer {cv.steering_deg}, spin {cv.spin_deg}"
            )
        front = cv.wheels["Wheel_FR"]
        rear = cv.wheels["Wheel_RR"]
        if abs(front.getH() - expected_steer) > 1e-4 or abs(front.getP() - expected_spin) > 1e-4:
            raise RuntimeError("Front wheel nodes did not steer and spin")
        if abs(rear.getH()) > 1e-6 or abs(rear.getP() - expected_spin) > 1e-4:
            raise RuntimeError("Rear wheel nodes did not spin without steering")
        cv.update(0.1, 26.0, 0.4)
        if not (cv.pitch_deg > 0.05 and cv.roll_deg < -0.05):
            raise RuntimeError(
                f"Car body did not pitch on acceleration or roll in a turn: "
                f"{cv.pitch_deg}, {cv.roll_deg}"
            )
        if (
            abs(cv.body_pivot.getP() - cv.pitch_deg) > 1e-4
            or abs(cv.body_pivot.getR() - cv.roll_deg) > 1e-4
        ):
            raise RuntimeError("Body pivot did not follow the car body tilt")
        cv.update(0.0, 0.0, 0.0)  # zero time must not divide by zero or change the spin
        cv.reset()
        if any(
            abs(getattr(cv, key)) > 1e-9
            for key in ("spin_deg", "steering_deg", "pitch_deg", "roll_deg")
        ):
            raise RuntimeError("Car visual reset did not clear the animation")
        for wheel in cv.wheels.values():
            if wheel.getHpr().length() > 1e-6:
                raise RuntimeError("Car visual reset did not level the wheels")

        # 6) Traffic car meshes: style triangle counts, two axles, bounds, and wheel spin.
        style_tris = {}
        for style in vehicle_mesh.TRAFFIC_STYLES:
            sample = build_traffic_car(f"traffic_probe_{style}", (0.8, 0.35, 0.3, 1.0), style)
            tris = count_triangles(sample)
            expected = vehicle_mesh.traffic_triangles(style)
            style_tris[style] = tris
            if tris != expected or tris < 300:
                raise RuntimeError(f"Traffic {style} has {tris} triangles, expected {expected}")
            if sample.find("**/axle_front").isEmpty() or sample.find("**/axle_rear").isEmpty():
                raise RuntimeError(f"Traffic {style} is missing its wheel axles")
            low, high = sample.getTightBounds()
            if abs(low[2]) > 0.05 or not (1.2 <= high[2] <= 2.2):
                raise RuntimeError(
                    f"Traffic {style} bounds are wrong: z {low[2]:.2f} to {high[2]:.2f}"
                )
            probe_car = TrafficCar(sample, (0, 0), (0, 1), 10.0, 12.0, random.Random(3))
            if len(probe_car.axles) != 2:
                raise RuntimeError(f"Traffic {style} did not find two spinning axles")
            probe_car.wheel_spin = 0.0
            probe_car.speed = 12.0
            probe_car.advance(0.5)
            expected_spin = (-math.degrees(12.0 * 0.5 / probe_car.wheel_radius)) % 360.0
            if abs(probe_car.wheel_spin - expected_spin) > 1e-6:
                raise RuntimeError(
                    f"Traffic {style} wheel spin is {probe_car.wheel_spin}, expected {expected_spin}"
                )
            if abs(probe_car.axles[0].getP() - probe_car.wheel_spin) > 1e-4:
                raise RuntimeError(f"Traffic {style} axles did not take the wheel spin")
            sample.removeNode()
        self._render_test_info = {
            "shader_glsl": "120",
            "sky_triangles": sky_tris,
            "car_triangles": car_tris,
            "car_nodes": 4,
            "renderer_headless": r.mode,
            "shader_fallback": RENDERER_CLASSIC,
            "traffic_triangles": style_tris,
        }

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

    def _run_world_lod_self_test(self) -> None:
        """Check the distant LOD ring: light tiles, no colliders, hand-off, culling, and cleanup."""
        # 1) Tile data: deterministic, one box per building or plaza, far lighter than near data.
        tiles_a = lod_boxes(2, -3)
        if tiles_a != lod_boxes(2, -3):
            raise RuntimeError("LOD tile data is not deterministic for the same chunk")
        if tiles_a == lod_boxes(7, 4):
            raise RuntimeError("Two different chunks got the same LOD tile layout")
        lots = generate_buildings(
            2,
            -3,
            seed=CITY_SEED,
            block_min=BLOCK_MARGIN,
            block_max=CHUNK_SIZE - BLOCK_MARGIN,
            chunk_size=CHUNK_SIZE,
        )
        if len(tiles_a) != LOD_BASE_BOXES + len(lots):
            raise RuntimeError(
                f"LOD tile has {len(tiles_a)} boxes, expected {LOD_BASE_BOXES + len(lots)}"
            )
        ox, oy = 2 * CHUNK_SIZE, -3 * CHUNK_SIZE
        for size, _color, center in tiles_a:
            if size[0] <= 0.0 or size[1] <= 0.0 or size[2] <= 0.0:
                raise RuntimeError("LOD tile box has an empty size")
            if not (
                ox - ROAD_HALF_WIDTH - 1e-6 <= center[0] <= ox + CHUNK_SIZE + ROAD_HALF_WIDTH + 1e-6
                and oy - ROAD_HALF_WIDTH - 1e-6 <= center[1] <= oy + CHUNK_SIZE + ROAD_HALF_WIDTH + 1e-6
                and center[2] - size[2] / 2.0 >= -0.02
                and center[2] + size[2] / 2.0 <= MAX_HEIGHT + 1e-6
            ):
                raise RuntimeError(f"LOD tile box is outside its chunk cell or underground: {center} {size}")
        lod_tris = len(tiles_a) * 12
        near_tris = len(build_chunk_data(2, -3).near_boxes) * 12
        if lod_tris * 4 > near_tris:
            raise RuntimeError(f"LOD tile is not light enough: {lod_tris} triangles vs {near_tris} near")

        # 2) Default ring (Medium, radius 3): 49 tiles, hidden under the 9 visible near chunks.
        streaming = self.streaming
        saved_radius = streaming.lod_radius
        if saved_radius != 3:
            raise RuntimeError(f"Default graphics detail should give a LOD radius of 3, got {saved_radius}")
        if (
            lod_view_distance(0) != 0.0
            or lod_view_distance(3) != 400.0
            or lod_view_distance(5) != 600.0
            or lod_view_distance(7) != 800.0
        ):
            raise RuntimeError("LOD fog distances are wrong")
        focus = (50.0, 50.0)
        streaming.preload(focus)
        expected_colliders = sum(len(build_chunk_data(*c).colliders) for c in streaming.loaded_coords())
        stats = streaming.preload_lod(focus, timeout=5.0)
        ring = lod_ring_coords((0, 0), 3)
        if streaming.lod_coords() != ring:
            raise RuntimeError(f"LOD ring at spawn is wrong: {len(streaming.lod_coords())} tiles")
        if (stats.lod_chunks, stats.lod_visible, stats.lod_hidden) != (49, 40, 9):
            raise RuntimeError(
                f"Default LOD counts are wrong: chunks={stats.lod_chunks} "
                f"visible={stats.lod_visible} hidden={stats.lod_hidden}"
            )
        if streaming.collider_count() != expected_colliders or stats.buildings <= 0:
            raise RuntimeError("LOD tiles changed the near collider count")
        for coord in ring:
            node = streaming.get_lod_node(coord)
            if node is None or node.isEmpty():
                raise RuntimeError(f"LOD tile {coord} is missing")
            near_chunk = streaming.get_chunk(coord)
            if near_chunk is not None and near_chunk.visible:
                if not node.isHidden():
                    raise RuntimeError(f"LOD tile {coord} overlaps a visible near chunk")
            elif node.isHidden():
                raise RuntimeError(f"LOD tile {coord} is hidden outside the near grid")
            if count_triangles(node) != len(lod_boxes(*coord)) * 12:
                raise RuntimeError(f"LOD tile {coord} has the wrong triangle count")

        # 3) Detail Low turns the ring off and removes every tile.
        streaming.set_lod_radius(0)
        stats = streaming.preload_lod(focus, timeout=3.0)
        if stats.lod_chunks != 0 or streaming.lod_coords():
            raise RuntimeError("LOD tiles stayed after the ring was turned off")
        if streaming.preload(focus).loaded != 9:
            raise RuntimeError("Near chunks changed when the LOD ring was turned off")

        # 4) Wider ring (High, radius 5): 121 tiles, 112 shown, 9 hidden below near chunks.
        streaming.set_lod_radius(5)
        stats = streaming.preload_lod(focus, timeout=6.0)
        if (stats.lod_chunks, stats.lod_visible, stats.lod_hidden) != (121, 112, 9):
            raise RuntimeError(
                f"High LOD counts are wrong: chunks={stats.lod_chunks} "
                f"visible={stats.lod_visible} hidden={stats.lod_hidden}"
            )

        # 5) Move 3 chunks (300 m): the ring follows, old tiles unload, old near chunks fall back to LOD.
        focus2 = (50.0, 350.0)
        streaming.preload(focus2)
        stats = streaming.preload_lod(focus2, timeout=8.0)
        ring2 = lod_ring_coords((0, 3), 5)
        if streaming.lod_coords() != ring2:
            raise RuntimeError(f"LOD ring after moving is wrong: {len(streaming.lod_coords())} tiles")
        if (stats.lod_chunks, stats.lod_visible, stats.lod_hidden) != (121, 112, 9):
            raise RuntimeError(
                f"LOD counts after moving are wrong: chunks={stats.lod_chunks} "
                f"visible={stats.lod_visible} hidden={stats.lod_hidden}"
            )
        if streaming.get_lod_node((0, -3)) is not None:
            raise RuntimeError("A LOD tile far behind the car was not removed")
        handoff = streaming.get_lod_node((0, 1))
        near_handoff = streaming.get_chunk((0, 1))
        if handoff is None or handoff.isHidden() or near_handoff is not None:
            raise RuntimeError("A chunk that left the near grid did not switch to its LOD tile")
        entered = streaming.get_chunk((0, 3))
        entered_lod = streaming.get_lod_node((0, 3))
        if entered is None or not entered.visible or entered.node.isHidden():
            raise RuntimeError("The chunk under the new position is not shown in detail")
        if entered_lod is None or not entered_lod.isHidden():
            raise RuntimeError("The LOD tile under the new position is not hidden behind the near chunk")

        # 6) A near chunk hidden by distance culling shows its LOD tile instead (no hole).
        stats = streaming.update((0.0, 300.0))
        culled = streaming.get_chunk((1, 4))
        culled_lod = streaming.get_lod_node((1, 4))
        if culled is None or culled.visible or not culled.node.isHidden():
            raise RuntimeError("The far corner chunk was not distance-culled from the chunk corner")
        if culled_lod is None or culled_lod.isHidden():
            raise RuntimeError("The distance-culled chunk left a hole; its LOD tile is hidden")
        if (stats.lod_visible, stats.lod_hidden, stats.hidden) != (113, 8, 1):
            raise RuntimeError(
                f"LOD culling fill counts are wrong: visible={stats.lod_visible} "
                f"hidden={stats.lod_hidden} culled={stats.hidden}"
            )

        # Restore the default ring and the spawn area for the checks that follow.
        streaming.set_lod_radius(saved_radius)
        streaming.preload(focus)
        streaming.preload_lod(focus, timeout=5.0)
        self._world_lod_test_info = {
            "tile_boxes": len(tiles_a),
            "tile_triangles": lod_tris,
            "near_triangles": near_tris,
            "radii_checked": [0, 3, 5],
            "tiles_at_radius_3": 49,
            "tiles_at_radius_5": 121,
            "culling_fill_counts": [113, 8, 1],
            "max_update_ms": round(streaming.max_update_ms, 3),
        }

    def _run_long_drive_self_test(self) -> None:
        """Stream along a 10.8 km road (5 minutes at 36 m/s) and check for leaks."""
        streaming = self.streaming
        y = -20.0
        end_y = y + LONG_DRIVE_DISTANCE
        streaming.preload((0.0, y))
        lod_expected = (2 * streaming.lod_radius + 1) ** 2
        streaming.preload_lod((0.0, y), timeout=5.0)
        steps_pending = 0
        max_loaded = 0
        max_ready = 0
        max_pending = 0
        max_attach = 0
        max_lod_chunks = 0
        max_lod_pending = 0
        while y < end_y - 1e-9:
            y = min(y + LONG_DRIVE_STEP, end_y)
            stats = streaming.update((0.0, y))
            steps_pending += 1
            max_loaded = max(max_loaded, stats.loaded)
            max_ready = max(max_ready, stats.ready)
            max_pending = max(max_pending, stats.pending)
            max_attach = max(max_attach, stats.attached_this_frame)
            max_lod_chunks = max(max_lod_chunks, stats.lod_chunks)
            max_lod_pending = max(max_lod_pending, stats.lod_pending)
            time.sleep(STREAMING_TEST_FRAME_SLEEP)

        # Let the last border and the last LOD tiles settle, then check both layers.
        deadline = time.perf_counter() + 5.0
        while True:
            stats = streaming.update((0.0, end_y))
            if (stats.loaded == 9 and stats.lod_chunks == lod_expected) or time.perf_counter() >= deadline:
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
        expected_lod = lod_ring_coords(center, streaming.lod_radius)
        if streaming.lod_coords() != expected_lod or stats.lod_chunks != lod_expected:
            raise RuntimeError(
                f"Wrong LOD ring after long drive: {len(streaming.lod_coords())} tiles, "
                f"expected {lod_expected}"
            )
        if max_lod_chunks > lod_expected:
            raise RuntimeError(f"LOD tile leak during long drive: {max_lod_chunks} tiles at once")
        if max_lod_pending > 2 * lod_expected:
            raise RuntimeError(f"LOD request queue grew too large: {max_lod_pending} pending tiles")
        if stats.lod_hidden != 9 or stats.lod_visible != lod_expected - 9:
            raise RuntimeError(
                f"LOD visibility after long drive is wrong: visible={stats.lod_visible} hidden={stats.lod_hidden}"
            )
        self._long_drive_test_info = {
            "distance_m": LONG_DRIVE_DISTANCE,
            "updates": steps_pending,
            "max_loaded": max_loaded,
            "max_ready": max_ready,
            "max_pending": max_pending,
            "max_attach_per_frame": max_attach,
            "max_update_ms": round(streaming.max_update_ms, 3),
            "final_buildings": stats.buildings,
            "lod_expected": lod_expected,
            "max_lod_chunks": max_lod_chunks,
            "max_lod_pending": max_lod_pending,
            "final_lod_chunks": stats.lod_chunks,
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

        # 3b) Meshes: all six body styles, two wheel axles per car, and spin with travel.
        styles_seen = sorted({str(car.np.getPythonTag("style")) for car in traffic.cars})
        for style in vehicle_mesh.TRAFFIC_STYLES:
            sample = build_traffic_car(f"traffic_probe_{style}", (0.9, 0.4, 0.3, 1.0), style)
            if count_triangles(sample) != vehicle_mesh.traffic_triangles(style):
                raise RuntimeError(f"Traffic {style} triangle count is wrong")
            sample.removeNode()
        for car in traffic.cars:
            if len(car.axles) != 2:
                raise RuntimeError(
                    f"A traffic car has {len(car.axles)} wheel axles, expected 2"
                )
            if str(car.np.getPythonTag("style")) not in vehicle_mesh.TRAFFIC_STYLES:
                raise RuntimeError(
                    f"Traffic car has an unknown style: {car.np.getPythonTag('style')!r}"
                )
        first_car = traffic.cars[0]
        spin_before = first_car.wheel_spin
        first_car.advance(0.5)
        spin_after = first_car.wheel_spin
        expected_spin = (
            spin_before - math.degrees(first_car.speed * 0.5 / first_car.wheel_radius)
        ) % 360.0
        if abs((spin_after - expected_spin + 180.0) % 360.0 - 180.0) > 1e-4:
            raise RuntimeError(f"Traffic wheel spin is {spin_after}, expected {expected_spin}")
        if abs(first_car.axles[0].getP() - spin_after) > 1e-4:
            raise RuntimeError("Traffic wheel axles did not follow the wheel spin")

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
            "styles": styles_seen,
            "traffic_triangles": {
                style: vehicle_mesh.traffic_triangles(style)
                for style in vehicle_mesh.TRAFFIC_STYLES
            },
            "max_update_ms": round(traffic.max_update_ms, 3),
        }

    def _run_pedestrian_self_test(self) -> None:
        """Check sidewalk loops, spawning, walking, pausing, hurrying, and removal."""
        # 1) Sidewalk loops: length, corners, headings, and staying on the sidewalk.
        expected_loop = 4.0 * (CHUNK_SIZE - 2.0 * PATH_INSET)
        if abs(LOOP_LENGTH - expected_loop) > 1e-9 or abs(LOOP_LENGTH - 338.0) > 1e-9:
            raise RuntimeError(f"Sidewalk loop length is wrong: {LOOP_LENGTH}")
        for block in ((0, 0), (3, -2), (-4, 5)):
            ox, oy = block[0] * CHUNK_SIZE, block[1] * CHUNK_SIZE
            x, y, heading = sidewalk_pose(block, 0.0, 1)
            # The south-west corner blends the heading by 45 degrees; the first
            # straight stretch runs north with heading 0.
            if (
                abs(x - (ox + PATH_INSET)) > 1e-6
                or abs(y - (oy + PATH_INSET)) > 1e-6
                or abs(abs(heading) - 45.0) > 1e-6
            ):
                raise RuntimeError(
                    f"Wrong sidewalk start at block {block}: {x}, {y}, {heading}"
                )
            x, y, heading = sidewalk_pose(block, 10.0, 1)
            if (
                abs(x - (ox + PATH_INSET)) > 1e-6
                or abs(y - (oy + PATH_INSET + 10.0)) > 1e-6
                or abs(heading) > 1e-6
            ):
                raise RuntimeError(
                    f"Wrong sidewalk straight stretch at block {block}: {x}, {y}, {heading}"
                )
            # Side midpoints: north side east (heading -90), east side south (180),
            # south side west (heading 90).
            midpoints = (
                (1.5 * SIDE_LENGTH, (ox + 50.0, oy + CHUNK_SIZE - PATH_INSET), 90.0),
                (2.5 * SIDE_LENGTH, (ox + CHUNK_SIZE - PATH_INSET, oy + 50.0), 180.0),
                (3.5 * SIDE_LENGTH, (ox + 50.0, oy + PATH_INSET), 90.0),
            )
            for s, (ex, ey), eh in midpoints:
                x, y, heading = sidewalk_pose(block, s, 1)
                if abs(x - ex) > 1e-6 or abs(y - ey) > 1e-6:
                    raise RuntimeError(
                        f"Wrong sidewalk midpoint at block {block} s={s}: {x}, {y}"
                    )
                if abs(abs(heading) - abs(eh)) > 1e-6:
                    raise RuntimeError(
                        f"Wrong sidewalk heading at block {block} s={s}: {heading}"
                    )
            # Wrap-around, and the opposite direction gives the opposite heading.
            wrapped = sidewalk_pose(block, 12.0 + LOOP_LENGTH, 1)
            forward = sidewalk_pose(block, 12.0, 1)
            if any(abs(a - b) > 1e-6 for a, b in zip(wrapped, forward)):
                raise RuntimeError("Sidewalk position does not wrap around the loop")
            reverse = sidewalk_pose(block, 12.0, -1)
            if abs(reverse[0] - forward[0]) > 1e-6 or abs(reverse[1] - forward[1]) > 1e-6:
                raise RuntimeError("Reverse sidewalk direction changed the position")
            diff = abs((forward[2] - reverse[2]) % 360.0 - 180.0)
            if diff > 1e-6:
                raise RuntimeError(
                    f"Reverse sidewalk heading is not opposite: {forward[2]}, {reverse[2]}"
                )
            for step in range(200):
                s = LOOP_LENGTH * step / 200.0
                for direction in (1, -1):
                    x, y, heading = sidewalk_pose(block, s, direction)
                    if not on_sidewalk(x, y, block):
                        raise RuntimeError(
                            f"Sidewalk pose left the sidewalk at block {block} s={s:.1f}"
                        )
                    nx, ny, _ = sidewalk_pose(block, s + 0.25 * direction, direction)
                    dx, dy = nx - x, ny - y
                    step_len = math.hypot(dx, dy)
                    if step_len < 0.2:
                        raise RuntimeError("Sidewalk heading probe did not move")
                    fx = -math.sin(math.radians(heading))
                    fy = math.cos(math.radians(heading))
                    if (dx * fx + dy * fy) / step_len < 0.65:
                        raise RuntimeError(
                            f"Pedestrian heading does not face along the sidewalk at block {block} s={s:.1f}"
                        )

        # 2) Preload: people stand on sidewalks of loaded blocks in the spawn ring.
        pedestrians = self.pedestrians
        focus = (0.0, -20.0)
        self.streaming.preload(focus)
        loaded = self.streaming.loaded_coords()
        stats = pedestrians.preload(focus, loaded)
        if pedestrians.max_pedestrians != MAX_PEDESTRIANS:
            raise RuntimeError(f"Pedestrian cap is wrong: {pedestrians.max_pedestrians}")
        if len(pedestrians.pedestrians) != MAX_PEDESTRIANS:
            raise RuntimeError(
                f"Expected {MAX_PEDESTRIANS} pedestrians after preload, got {len(pedestrians.pedestrians)}"
            )
        if (
            stats.pedestrians != MAX_PEDESTRIANS
            or stats.walking != MAX_PEDESTRIANS
            or stats.pausing != 0
            or stats.spawned < MAX_PEDESTRIANS
        ):
            raise RuntimeError(f"Pedestrian stats after preload are wrong: {stats}")
        for person in pedestrians.pedestrians:
            dist = math.hypot(person.x - focus[0], person.y - focus[1])
            if not (
                PEDESTRIAN_SPAWN_MIN_DISTANCE - 1e-6
                <= dist
                <= PEDESTRIAN_SPAWN_MAX_DISTANCE + 1e-6
            ):
                raise RuntimeError(f"Pedestrian spawned {dist:.1f} m from the player")
            if person.block not in loaded:
                raise RuntimeError("Pedestrian spawned on a block whose chunk is not loaded")
            if not on_sidewalk(person.x, person.y, person.block):
                raise RuntimeError("Pedestrian spawned off the sidewalk")
            if abs(person.np.getZ() - SIDEWALK_HEIGHT) > 1e-4:
                raise RuntimeError(
                    f"Pedestrian feet are at z={person.np.getZ():.2f}, expected {SIDEWALK_HEIGHT}"
                )
            if (
                abs(person.np.getX() - person.x) > 1e-4
                or abs(person.np.getY() - person.y) > 1e-4
            ):
                raise RuntimeError("Pedestrian scene node does not match its position")
            if person.state != WALK:
                raise RuntimeError(f"Pedestrian spawned in state {person.state}")
            if not (
                PEDESTRIAN_MIN_SPEED - 1e-6
                <= person.walk_speed
                <= PEDESTRIAN_MAX_SPEED + 1e-6
            ):
                raise RuntimeError(f"Pedestrian walk speed out of range: {person.walk_speed}")
        for a in range(len(pedestrians.pedestrians)):
            for b in range(a + 1, len(pedestrians.pedestrians)):
                pa, pb = pedestrians.pedestrians[a], pedestrians.pedestrians[b]
                if math.hypot(pa.x - pb.x, pa.y - pb.y) < PEDESTRIAN_MIN_SPACING - 1e-6:
                    raise RuntimeError("Two pedestrians spawned too close together")
        triangles = count_triangles(pedestrians.pedestrians[0].np)
        if triangles != PEDESTRIAN_TRIANGLES:
            raise RuntimeError(
                f"Pedestrian mesh has {triangles} triangles, expected {PEDESTRIAN_TRIANGLES}"
            )
        for person in pedestrians.pedestrians:
            if not person.rig.has_all_parts():
                raise RuntimeError("A pedestrian rig is missing joint parts")
            for part_name in PEDESTRIAN_PART_NAMES:
                if person.np.find(f"**/{part_name}").isEmpty():
                    raise RuntimeError(f"A pedestrian is missing the {part_name} part")

        # 2b) Pose curves: legs and arms swing, knees bend on the forward swing, hurry is bigger.
        a = walk_pose(0.0, EFFORT_WALK)
        b = walk_pose(math.pi / 2.0, EFFORT_WALK)
        if abs(a["thigh_l"]) > 1e-6 or a["shin_l"] > -1.0 or abs(a["shin_r"]) > 1e-6:
            raise RuntimeError(f"Walk pose at phase 0 is wrong: {a}")
        if b["thigh_l"] <= 10.0 or b["arm_l"] >= -5.0 or b["thigh_l"] * b["arm_l"] >= 0.0:
            raise RuntimeError(f"Walk pose at phase pi/2 does not swing the left leg and arm opposite: {b}")
        if b["thigh_r"] >= -10.0 or abs(b["shin_l"]) > 1e-6:
            raise RuntimeError(f"Walk pose at phase pi/2 is wrong for the trailing leg: {b}")
        calm = walk_pose(math.pi / 2.0, 0.0)
        fast = walk_pose(math.pi / 2.0, 1.0)
        if not (
            fast["thigh_l"] > calm["thigh_l"]
            and fast["arm_l"] < calm["arm_l"]
            and fast["torso_pitch"] < calm["torso_pitch"]
            and fast["fore_l"] > calm["fore_l"]
        ):
            raise RuntimeError(f"Hurry pose is not bigger than the calm walk: {calm} vs {fast}")
        for phase in (0.3, 1.7, 4.2):
            for effort in (0.0, 0.5, 1.0):
                pose = walk_pose(phase, effort)
                for key, value in pose.items():
                    if not math.isfinite(value) or abs(value) > 80.0:
                        raise RuntimeError(f"Walk pose {key} is out of range: {value}")
        idle_a = idle_pose(0.0)
        idle_b = idle_pose(2.5)
        if abs(idle_a["thigh_l"]) > 5.0 or abs(idle_b["torso_yaw"] - idle_a["torso_yaw"]) < 0.5:
            raise RuntimeError("Idle pose does not keep the legs calm and sway the torso")
        if pedestrian_pose(1.0, EFFORT_WALK, 0.0, 1.0) != idle_pose(1.0):
            raise RuntimeError("A fully idle blend did not give the idle pose")
        if pedestrian_pose(1.0, EFFORT_WALK, 1.0, 1.0) != walk_pose(1.0, EFFORT_WALK):
            raise RuntimeError("A fully walking blend did not give the walk pose")
        if stride_length(EFFORT_HURRY) >= stride_length(EFFORT_WALK):
            raise RuntimeError("Hurry stride is not shorter than the walk stride")
        phase_after = advance_phase(0.0, 1.2, EFFORT_WALK, 1.0)
        if phase_after <= 0.5:
            raise RuntimeError(f"Walk phase did not advance for 1.2 m/s: {phase_after}")
        if advance_phase(0.0, 1.9, EFFORT_HURRY, 0.5) <= advance_phase(
            0.0, 1.2, EFFORT_WALK, 0.5
        ):
            raise RuntimeError("Hurrying does not step faster than walking")

        # 3) Walk for 3 seconds in 1/30 s steps with a wide loaded set.
        dt = 1.0 / 30.0
        wide_loaded = {(i, j) for i in range(-4, 5) for j in range(-4, 5)}
        start_pose = {person: (person.x, person.y) for person in pedestrians.pedestrians}
        max_step = 0.0
        swing = {key: (float("inf"), float("-inf")) for key in ("thigh", "shin", "arm", "torso_z")}
        for _ in range(90):
            before = {person: (person.x, person.y) for person in pedestrians.pedestrians}
            pedestrians.update(dt, focus, wide_loaded, car_speed=0.0)
            if len(pedestrians.pedestrians) > MAX_PEDESTRIANS:
                raise RuntimeError("Pedestrian count went over the cap")
            for person in pedestrians.pedestrians:
                if person not in before:
                    raise RuntimeError("A new pedestrian appeared during the short move check")
                bx, by = before[person]
                step = math.hypot(person.x - bx, person.y - by)
                if step > max_step:
                    max_step = step
                if not on_sidewalk(person.x, person.y, person.block):
                    raise RuntimeError(
                        f"Pedestrian left the sidewalk at ({person.x:.2f}, {person.y:.2f})"
                    )
                rig = person.rig
                for key, value in (
                    ("thigh", rig.thigh_l.getP()),
                    ("shin", rig.shin_l.getP()),
                    ("arm", rig.arm_l.getP()),
                    ("torso_z", rig.torso.getZ()),
                ):
                    low, high = swing[key]
                    if value < low:
                        swing[key] = (value, high)
                    elif value > high:
                        swing[key] = (low, value)
        swing_range = {key: swing[key][1] - swing[key][0] for key in swing}
        if not (
            swing_range["thigh"] > 30.0
            and swing_range["shin"] > 25.0
            and swing_range["arm"] > 15.0
            and swing_range["torso_z"] > 0.01
        ):
            raise RuntimeError(f"Pedestrian walk animation range is too small: {swing_range}")
        if set(pedestrians.pedestrians) != set(start_pose):
            raise RuntimeError("Pedestrians were removed during the short move check")
        step_limit = PEDESTRIAN_MAX_SPEED * dt + 0.02
        if max_step > step_limit:
            raise RuntimeError(
                f"Pedestrian jumped {max_step:.3f} m in one step (limit {step_limit:.3f} m)"
            )
        moved = [
            math.hypot(person.x - start_pose[person][0], person.y - start_pose[person][1])
            for person in pedestrians.pedestrians
        ]
        movers = sum(1 for distance in moved if distance >= 1.0)
        if movers < MAX_PEDESTRIANS - 4:
            raise RuntimeError(
                f"Only {movers} pedestrians walked at least 1 m in 3 seconds"
            )

        # 4) Pause: a paused person stays still, then walks on. A close moving car
        # ends the pause and makes the person hurry.
        person = pedestrians.pedestrians[0]
        person.state = PAUSE
        person.pause_left = 0.2
        px, py = person.x, person.y
        pedestrians.update(0.1, focus, wide_loaded, car_speed=0.0)
        if (
            person.state != PAUSE
            or abs(person.x - px) > 1e-9
            or abs(person.y - py) > 1e-9
        ):
            raise RuntimeError("A paused pedestrian moved or left the pause state")
        pedestrians.update(0.15, focus, wide_loaded, car_speed=0.0)
        if person.state != WALK:
            raise RuntimeError("A paused pedestrian did not walk again after the pause")
        if abs(person.x - px) > 1e-9 or abs(person.y - py) > 1e-9:
            raise RuntimeError("A pedestrian moved during the step that ended its pause")
        pedestrians.update(dt, focus, wide_loaded, car_speed=0.0)
        if math.hypot(person.x - px, person.y - py) < 0.01:
            raise RuntimeError("A pedestrian did not move after its pause ended")

        person.state = PAUSE
        person.pause_left = 2.0
        px, py = person.x, person.y
        pedestrians.update(dt, (px, py), wide_loaded, car_speed=10.0)
        hurry_step = math.hypot(person.x - px, person.y - py)
        hurry_expected = person.walk_speed * HURRY_FACTOR * dt
        if not person.hurry or person.state != WALK:
            raise RuntimeError("A close moving car did not end the pause and start a hurry")
        if not (hurry_expected * 0.6 <= hurry_step <= hurry_expected + 1e-6):
            raise RuntimeError(
                f"A hurrying pedestrian moved {hurry_step:.3f} m, expected about {hurry_expected:.3f} m"
            )
        if hurry_expected <= person.walk_speed * dt:
            raise RuntimeError("Hurrying is not faster than walking")
        pedestrians.update(dt, (person.x, person.y), wide_loaded, car_speed=0.0)
        if person.hurry:
            raise RuntimeError("A pedestrian hurried with a stopped car nearby")

        # 4b) Standing still: the figure blends to the idle pose, sways slowly, and stays put.
        idle_person = pedestrians.pedestrians[0]
        idle_person.state = PAUSE
        idle_person.pause_left = 6.0
        idle_x, idle_y = idle_person.x, idle_person.y
        for _ in range(6):
            pedestrians.update(0.4, focus, wide_loaded, car_speed=0.0)
        yaw_a = idle_person.rig.torso.getH()
        for _ in range(6):
            pedestrians.update(0.4, focus, wide_loaded, car_speed=0.0)
        yaw_b = idle_person.rig.torso.getH()
        idle_sway = abs(yaw_b - yaw_a)
        if (
            idle_person.state != PAUSE
            or abs(idle_person.x - idle_x) > 1e-9
            or abs(idle_person.y - idle_y) > 1e-9
        ):
            raise RuntimeError("A standing pedestrian moved while paused for the idle pose")
        if (
            idle_sway < 0.2
            or abs(idle_person.rig.thigh_l.getP()) > 5.0
            or abs(idle_person.rig.shin_r.getP()) > 5.0
        ):
            raise RuntimeError(
                f"Idle pose is wrong: sway {idle_sway:.2f} deg, "
                f"thigh {idle_person.rig.thigh_l.getP():.2f}, shin {idle_person.rig.shin_r.getP():.2f}"
            )
        if idle_person.blend > 0.01:
            raise RuntimeError(f"Idle pose blend did not settle: {idle_person.blend:.3f}")
        idle_person.pause_left = 0.0
        pedestrians.update(0.05, focus, wide_loaded, car_speed=0.0)
        if idle_person.state != WALK:
            raise RuntimeError("A pedestrian did not walk again after the idle pose check")

        # 5) Jump 400 m ahead: people behind are removed and new ones spawn nearby.
        far_focus = (0.0, focus[1] + 400.0)
        self.streaming.preload(far_focus)
        far_loaded = self.streaming.loaded_coords()
        old_people = list(pedestrians.pedestrians)
        pedestrians.update(0.05, far_focus, far_loaded, car_speed=0.0)
        if any(any(person is old for old in old_people) for person in pedestrians.pedestrians):
            raise RuntimeError("Pedestrians far behind the player were not removed")
        for _ in range(90):
            pedestrians.update(0.1, far_focus, far_loaded, car_speed=0.0)
        if pedestrians.stats.pedestrians != MAX_PEDESTRIANS:
            raise RuntimeError(
                f"New pedestrians did not fill the ring after the jump: {pedestrians.stats.pedestrians}"
            )
        for person in pedestrians.pedestrians:
            dist = math.hypot(person.x - far_focus[0], person.y - far_focus[1])
            if dist > PEDESTRIAN_DESPAWN_DISTANCE:
                raise RuntimeError(f"A pedestrian stayed {dist:.1f} m from the player")
            if person.block not in far_loaded:
                raise RuntimeError("A pedestrian is on a block chunk that is not loaded")
            if not on_sidewalk(person.x, person.y, person.block):
                raise RuntimeError("A pedestrian left the sidewalk after respawning")
        after_jump = len(pedestrians.pedestrians)

        # Back to the spawn area for the checks that follow.
        self.streaming.preload(focus)
        pedestrians.preload(focus, self.streaming.loaded_coords())
        self._pedestrian_test_info = {
            "blocks_checked": 3,
            "loop_length_m": round(LOOP_LENGTH, 2),
            "pedestrians_at_spawn": len(start_pose),
            "mesh_triangles": triangles,
            "mesh_boxes": PEDESTRIAN_BOXES,
            "rig_parts": len(PEDESTRIAN_PART_NAMES),
            "thigh_swing_deg": round(swing_range["thigh"], 1),
            "knee_swing_deg": round(swing_range["shin"], 1),
            "arm_swing_deg": round(swing_range["arm"], 1),
            "torso_bob_m": round(swing_range["torso_z"], 4),
            "idle_sway_deg": round(idle_sway, 2),
            "movers_m_3s": movers,
            "max_step_m": round(max_step, 3),
            "hurry_step_m": round(hurry_step, 3),
            "pedestrians_after_jump": after_jump,
            "max_update_ms": round(pedestrians.max_update_ms, 3),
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
        for filename in (
            "music_loop.wav",
            "music_drive.wav",
            "ui_click.wav",
            "engine_loop.wav",
            "delivery_chime.wav",
        ):
            if not asset_path("audio", filename).is_file():
                raise RuntimeError(f"Missing shell audio file: {filename}")
        if self.audio.loaded != 5:
            raise RuntimeError(f"Audio files did not load: {self.audio.loaded} of 5")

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
        if fake_audio.loaded != 5:
            raise RuntimeError("Audio manager did not load all five sound files")
        fake_music, fake_click, fake_engine, fake_chime, fake_drive = fake_loader.sounds
        if (
            not fake_music.path.endswith("music_loop.wav")
            or not fake_click.path.endswith("ui_click.wav")
            or not fake_engine.path.endswith("engine_loop.wav")
            or not fake_chime.path.endswith("delivery_chime.wav")
            or not fake_drive.path.endswith("music_drive.wav")
        ):
            raise RuntimeError("Audio manager loaded the wrong sound files")
        if (
            abs(fake_music.volume - 0.5) > 1e-9
            or abs(fake_click.volume - 0.4) > 1e-9
            or abs(fake_chime.volume - 0.4) > 1e-9
            or abs(fake_drive.volume - 0.5) > 1e-9
        ):
            raise RuntimeError("Initial music and effects gains are wrong")
        if fake_audio.station_count != 2 or fake_audio.station_names != ("Vice FM", "Neon 84"):
            raise RuntimeError(f"Radio stations are wrong: {fake_audio.station_names}")
        fake_audio.start_music()
        fake_audio.start_music()
        if fake_music.plays != 1 or not fake_music.loop:
            raise RuntimeError("Music did not start once as a loop")
        fake_audio.play_effect("click")
        if fake_click.plays != 1:
            raise RuntimeError("Click effect did not play")
        fake_audio.play_effect("chime")
        if fake_chime.plays != 1:
            raise RuntimeError("Delivery chime effect did not play")
        fake_audio.next_station()
        if (
            fake_audio.station_name != "Neon 84"
            or fake_audio.station_index != 1
            or fake_music.stops != 1
            or fake_drive.plays != 1
            or not fake_drive.loop
        ):
            raise RuntimeError("Radio did not switch to the second station while playing")
        fake_audio.next_station()
        if (
            fake_audio.station_name != "Vice FM"
            or fake_drive.stops != 1
            or fake_music.plays != 2
        ):
            raise RuntimeError("Radio did not wrap back to the first station")
        fake_audio.apply_volumes(0.5, 0.5, 0.4)
        if (
            abs(fake_music.volume - 0.25) > 1e-9
            or abs(fake_drive.volume - 0.25) > 1e-9
            or abs(fake_click.volume - 0.2) > 1e-9
            or abs(fake_chime.volume - 0.2) > 1e-9
        ):
            raise RuntimeError("Volume changes did not reach the playing sounds")
        fake_audio.apply_volumes(0.0, 1.0, 1.0)
        if (
            fake_music.volume != 0.0
            or fake_drive.volume != 0.0
            or fake_click.volume != 0.0
            or fake_chime.volume != 0.0
        ):
            raise RuntimeError("Master volume 0 did not mute the sounds")
        fake_audio.shutdown()
        if fake_music.stops != 2 or fake_drive.stops != 1:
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
                graphics_detail=GRAPHICS_HIGH,
                renderer=RENDERER_SHADER,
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
                        "graphics_detail": "weird",
                        "renderer": "weird",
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
                or bad.graphics_detail != GRAPHICS_MEDIUM
                or bad.renderer != RENDERER_AUTO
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
                or old.graphics_detail != GRAPHICS_MEDIUM
                or old.renderer != RENDERER_AUTO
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

                # Graphics detail: Medium -> High -> Ultra -> Low -> Medium, applied at once.
                press("arrow_down")
                ui_text("graphics_detail", "Medium")
                if self.streaming.lod_radius != 3 or abs(self.renderer.fog_far - 400.0) > 1e-6:
                    raise RuntimeError(
                        f"Default graphics detail is wrong: radius {self.streaming.lod_radius}, "
                        f"fog far {self.renderer.fog_far}"
                    )
                press("arrow_right")
                if self.settings.graphics_detail != GRAPHICS_HIGH:
                    raise RuntimeError("Graphics detail did not change to High")
                ui_text("graphics_detail", "High")
                saved({"graphics_detail": GRAPHICS_HIGH})
                if self.streaming.lod_radius != 5 or abs(self.renderer.fog_far - 600.0) > 1e-6:
                    raise RuntimeError(
                        f"High graphics detail did not apply: radius {self.streaming.lod_radius}, "
                        f"fog far {self.renderer.fog_far}"
                    )
                if (
                    self.renderer.fog is None
                    or abs(self.renderer.fog.getLinearOpaquePoint()[1] - 600.0) > 1e-4
                ):
                    raise RuntimeError("High graphics detail did not reach the classic fog")
                press("arrow_right")
                if self.settings.graphics_detail != GRAPHICS_ULTRA:
                    raise RuntimeError("Graphics detail did not change to Ultra")
                ui_text("graphics_detail", "Ultra")
                saved({"graphics_detail": GRAPHICS_ULTRA})
                if self.streaming.lod_radius != 7 or abs(self.renderer.fog_far - 800.0) > 1e-6:
                    raise RuntimeError(
                        f"Ultra graphics detail did not apply: radius {self.streaming.lod_radius}, "
                        f"fog far {self.renderer.fog_far}"
                    )
                press("arrow_right")
                if self.settings.graphics_detail != GRAPHICS_LOW:
                    raise RuntimeError("Graphics detail did not change to Low")
                ui_text("graphics_detail", "Low")
                saved({"graphics_detail": GRAPHICS_LOW})
                stats = self.streaming.update(self.car.get_state().position)
                if (
                    self.streaming.lod_radius != 0
                    or stats.lod_chunks != 0
                    or abs(self.renderer.fog_far - 200.0) > 1e-6
                ):
                    raise RuntimeError(
                        f"Low graphics detail did not turn the LOD ring off: radius "
                        f"{self.streaming.lod_radius}, tiles {stats.lod_chunks}, fog far {self.renderer.fog_far}"
                    )
                press("arrow_right")
                if self.settings.graphics_detail != GRAPHICS_MEDIUM:
                    raise RuntimeError("Graphics detail did not wrap back to Medium")
                ui_text("graphics_detail", "Medium")
                saved({"graphics_detail": GRAPHICS_MEDIUM})
                if self.streaming.lod_radius != 3 or abs(self.renderer.fog_far - 400.0) > 1e-6:
                    raise RuntimeError("Graphics detail did not return to Medium")
                self.streaming.preload_lod(self.car.get_state().position, timeout=5.0)

                # Renderer: Auto -> Shader (GLSL) -> Classic (no shader) -> Auto, applied at once.
                press("arrow_down")
                ui_text("renderer", "Auto")
                press("arrow_right")
                if self.settings.renderer != RENDERER_SHADER:
                    raise RuntimeError("Renderer did not change to the shader mode")
                ui_text("renderer", "Shader (GLSL)")
                saved({"renderer": RENDERER_SHADER})
                if self.renderer.mode != RENDERER_SHADER or not node_uses_shader(self.scene.ground):
                    raise RuntimeError("The shader renderer setting did not apply to the scene")
                if self.render.getFog() is not None or node_uses_shader(self.scene.sky):
                    raise RuntimeError("Shader mode kept fog or put a shader on the sky")
                press("arrow_right")
                if self.settings.renderer != RENDERER_CLASSIC:
                    raise RuntimeError("Renderer did not change to classic mode")
                ui_text("renderer", "Classic (no shader)")
                saved({"renderer": RENDERER_CLASSIC})
                if self.renderer.mode != RENDERER_CLASSIC or node_uses_shader(self.scene.ground):
                    raise RuntimeError("The classic renderer setting did not clear the shader")
                if self.render.getFog() is None or self.renderer.fog is None:
                    raise RuntimeError("The classic renderer setting did not restore fog")
                press("arrow_right")
                if self.settings.renderer != RENDERER_AUTO:
                    raise RuntimeError("Renderer did not wrap back to Auto")
                ui_text("renderer", "Auto")
                saved({"renderer": RENDERER_AUTO})
                if self.renderer.mode != RENDERER_CLASSIC:
                    raise RuntimeError("Auto renderer should be classic without a window")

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
                self._apply_renderer()
                self.streaming.preload(self.car.get_state().position)
                self.streaming.preload_lod(self.car.get_state().position, timeout=5.0)
                self.traffic.preload(
                    self.car.get_state().position, self.streaming.loaded_coords()
                )
                self.pedestrians.preload(
                    self.car.get_state().position, self.streaming.loaded_coords()
                )
                self.input.clear()

        self._shell_test_info = {
            "settings_fields_round_tripped": len(fields(Settings)),
            "display_modes_checked": 3,
            "settings_rows_checked": 9,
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
        if manager.loaded != 5 or not manager.engine.loaded:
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
        if self.audio.loaded != 5 or not self.audio.engine.loaded:
            raise RuntimeError(
                f"Engine audio file did not load in the game: {self.audio.loaded} sounds"
            )
        if self.audio.station_count != 2 or self.audio.station_names != ("Vice FM", "Neon 84"):
            raise RuntimeError(f"Real radio stations are wrong: {self.audio.station_names}")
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

        # Pedestrian dots: inside the map they show, outside or unused they hide.
        pedestrian_dots = minimap.pedestrian_dots
        if len(pedestrian_dots) != 16:
            raise RuntimeError(
                f"Minimap pedestrian dot count is wrong: {len(pedestrian_dots)}"
            )
        hud.set_map(
            (53.0, -27.0, 0.82),
            0.0,
            [],
            [DotCar(78.0, -27.0), DotCar(300.0, -27.0)] + [DotCar(53.0, -27.0)] * 20,
        )
        if pedestrian_dots[0].isHidden() or abs(
            pedestrian_dots[0].getX() - 25.0 * MAP_SCALE
        ) > 1e-6:
            raise RuntimeError("A pedestrian dot near the car is missing or misplaced")
        if not pedestrian_dots[1].isHidden():
            raise RuntimeError("A pedestrian dot far from the car is still shown")
        hud.set_map((53.0, -27.0, 0.82), 0.0, [], [])
        if not pedestrian_dots[0].isHidden():
            raise RuntimeError("A pedestrian dot stayed on the map with no pedestrians")

        # Mission target dot on the map: shows inside the map, clamps at the edge.
        target_dot = minimap.target_dot
        hud.set_map((53.0, -27.0, 0.82), 0.0, [], [], (93.0, -27.0, "pickup"))
        if (
            target_dot.isHidden()
            or abs(target_dot.getX() - 40.0 * MAP_SCALE) > 1e-6
            or abs(target_dot.getZ()) > 1e-6
        ):
            raise RuntimeError("A pickup target dot is missing or misplaced")
        hud.set_map((53.0, -27.0, 0.82), 0.0, [], [], (-347.0, -27.0, "dropoff"))
        target_limit = MAP_HALF - TARGET_DOT
        if (
            target_dot.isHidden()
            or abs(target_dot.getX() + target_limit) > 1e-6
            or abs(target_dot.getZ()) > 1e-6
        ):
            raise RuntimeError("A far dropoff target dot did not stop at the map edge")
        target_color = target_dot["frameColor"]
        if abs(target_color[0] - 1.0) > 1e-6 or abs(target_color[1] - 0.35) > 1e-6:
            raise RuntimeError("The dropoff target dot color is wrong")
        hud.set_map((53.0, -27.0, 0.82), 0.0, [], [])
        if not target_dot.isHidden():
            raise RuntimeError("The target dot stayed on the map with no mission target")
        hud.set_mission_text("Delivery: pick up   Time: 30 s")
        if hud.mission_text.getText() != "Delivery: pick up   Time: 30 s":
            raise RuntimeError("Mission HUD text was not set")
        hud.set_radio_text("Radio: Vice FM")
        if hud.radio_text.getText() != "Radio: Vice FM":
            raise RuntimeError("Radio HUD text was not set")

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
        if not any(not dot.isHidden() for dot in pedestrian_dots):
            raise RuntimeError("No pedestrian dots showed on the map while driving")
        if hud.pedestrian_text.getText() != f"Pedestrians: {len(self.pedestrians.pedestrians)}":
            raise RuntimeError(
                f"Pedestrian HUD text is wrong: {hud.pedestrian_text.getText()!r}"
            )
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
            "pedestrian_dots": len(pedestrian_dots),
        }

    def _run_ui_self_test(self) -> None:
        """Check the loading screen, loading state, flat UI frames, and screen layout."""
        # 1) Shell loading state: only finish_loading() leaves it, and only to the menu.
        loading_shell = Shell(LOADING)
        if loading_shell.state != LOADING:
            raise RuntimeError("Shell did not start in the loading state")
        for name in (
            "start_game",
            "pause",
            "resume",
            "open_settings",
            "close_settings",
            "to_menu",
        ):
            if getattr(loading_shell, name)():
                raise RuntimeError(f"Shell.{name}() was allowed during the loading screen")
        if not loading_shell.finish_loading() or loading_shell.state != MENU:
            raise RuntimeError("finish_loading() did not open the main menu")
        if loading_shell.finish_loading():
            raise RuntimeError("finish_loading() was allowed twice")
        if not loading_shell.start_game() or loading_shell.state != PLAYING:
            raise RuntimeError("Play was blocked after loading finished")
        if Shell().state != MENU or Shell("weird").state != MENU or Shell(PLAYING).state != PLAYING:
            raise RuntimeError("Shell start state fallback is wrong")

        # Every colored frame, pill, highlight, and bar must use TFlat; relief=None draws nothing.
        flat_count = 0
        problems: list[str] = []

        def check_flat(widget, label: str) -> None:
            nonlocal flat_count
            styles = getattr(widget, "frameStyle", None)
            if styles is None:
                return
            for style in styles:
                if style.getColor()[3] > 0.01:
                    flat_count += 1
                    if style.getType() != PGFrameStyle.TFlat:
                        problems.append(f"{label}:{widget.getName()}")
                        break

        # 2) Loading screen: bar fill, percent, stage, tip rotation, show/hide, destroy.
        probe = LoadingScreen(self)
        try:
            if probe.root.isHidden() or not probe.visible:
                raise RuntimeError("A new loading screen is hidden")
            if probe.fraction != 0.0 or probe.percent_text.getText() != "0%" or probe.fill_width != 0.0:
                raise RuntimeError("A new loading screen does not start at 0%")
            if probe.stage_text.getText() != INITIAL_LOADING_STAGE or probe.tip_index != 0:
                raise RuntimeError("A new loading screen does not show the first stage and tip")
            if not probe.fill_cap.isHidden():
                raise RuntimeError("The bar cap shows at 0%")
            check_flat(probe.root, "loading")
            for frame in probe._frames:
                check_flat(frame, "loading")
            probe.set_progress(0.5, "Loading city blocks")
            if abs(probe.fill_width - BAR_FILL_WIDTH * 0.5) > 1e-6:
                raise RuntimeError(f"Half progress fills the bar to {probe.fill_width}")
            if probe.percent_text.getText() != "50%" or probe.stage_text.getText() != "Loading city blocks":
                raise RuntimeError("Half progress did not update the percent and stage lines")
            if probe.tip_index != 1 or probe.tip_text.getText() != f"TIP  {LOADING_TIPS[1]}":
                raise RuntimeError("A new stage did not rotate the loading tip")
            if probe.fill_cap.isHidden():
                raise RuntimeError("The bar cap is hidden at half progress")
            cap_x1 = probe.fill_cap["frameSize"][1]
            if abs(cap_x1 - (-0.62 + BAR_FILL_WIDTH * 0.5)) > 1e-6:
                raise RuntimeError("The bar cap is not at the end of the fill")
            probe.set_progress(0.6, "Loading city blocks")
            if probe.tip_index != 1:
                raise RuntimeError("The loading tip changed without a new stage")
            probe.set_progress(2.0, "Ready to drive")
            if probe.fraction != 1.0 or probe.percent_text.getText() != "100%":
                raise RuntimeError("Progress above 1 did not clamp to 100%")
            if abs(probe.fill_width - BAR_FILL_WIDTH) > 1e-6:
                raise RuntimeError("Full progress does not fill the whole bar")
            if probe.tip_index != 2:
                raise RuntimeError("The loading tip did not advance on the next stage")
            for bad in ("abc", -3.0, float("nan"), float("inf")):
                probe.set_progress(bad, None)
            if probe.fraction != 0.0 or probe.percent_text.getText() != "0%":
                raise RuntimeError("Bad progress values did not clamp to 0%")
            if not probe.fill_cap.isHidden():
                raise RuntimeError("The bar cap stayed on at 0%")
            probe.hide()
            if probe.visible or not probe.root.isHidden():
                raise RuntimeError("hide() did not hide the loading screen")
            probe.show()
            if not probe.visible:
                raise RuntimeError("show() did not show the loading screen")
            probe.bring_to_front()
        finally:
            probe.destroy()

        # 3) Menus: flat frames, visible overlay and accent rule, rows fit their screens.
        hud = self.hud
        screens = (
            ("main", self.menus.main_screen),
            ("pause", self.menus.pause_screen),
            ("settings", self.menus.settings_screen),
        )
        for name, screen in screens:
            check_flat(screen.root, name)
            check_flat(screen.accent, name)
            if screen.root["frameColor"][3] < 0.8:
                raise RuntimeError(f"The {name} menu overlay is too see-through")
            if screen.accent.frameStyle[0].getType() != PGFrameStyle.TFlat:
                raise RuntimeError(f"The {name} menu accent rule is not a flat frame")
            for row in screen.rows:
                check_flat(row.highlight, name)
                if row.spec.kind == "action":
                    check_flat(row.button, name)
                    if row.button["frameColor"][0][3] < 0.5:
                        raise RuntimeError(f"The {name} action button {row.spec.name!r} has no pill")
                else:
                    check_flat(row.left, name)
                    check_flat(row.value_button, name)
                    check_flat(row.right, name)
                    if row.value_button["frameColor"][0][3] < 0.5:
                        raise RuntimeError(f"The {name} value box {row.spec.name!r} has no pill")
            ys = screen.row_ys
            if len(ys) != len(screen.rows) or not ys:
                raise RuntimeError(f"The {name} menu row list is wrong")
            top = max(ys) + 0.06
            bottom = min(ys) - 0.06
            if top >= screen.accent_z - 0.015 or bottom <= screen.footer_z + 0.05:
                raise RuntimeError(
                    f"The {name} rows do not fit between the title rule and the footer: "
                    f"top {top:.3f}, bottom {bottom:.3f}"
                )

        # Settings choice rows: labels clear the arrows, values stay inside the row.
        settings_screen = self.menus.settings_screen
        settings_screen.refresh()
        max_value_half = 0.0
        for row in settings_screen.rows:
            if row.spec.kind != "choice":
                continue
            if len(row.spec.label) > 0 and row.spec.label:
                label_width = text_width(row.spec.label, 0.057)
                if -0.80 + label_width > -0.14:
                    raise RuntimeError(
                        f"The settings label {row.spec.label!r} overlaps the left arrow"
                    )
            half = max(abs(row.value_button.bounds[0]), abs(row.value_button.bounds[1])) * 0.060
            max_value_half = max(max_value_half, half)
            if half > 0.25:
                raise RuntimeError(
                    f"The settings value {row.spec.name!r} is too wide for its row: {half:.3f}"
                )

        # 4) HUD: flat panels, fit checks on the longest lines, show/hide with panels.
        for node in hud._nodes:
            check_flat(node, "hud")
        minimap = hud.minimap
        for frame in (
            [minimap.root, minimap.player_marker, minimap.target_dot]
            + list(minimap.vertical_lines)
            + list(minimap.horizontal_lines)
            + list(minimap.traffic_dots)
            + list(minimap.pedestrian_dots)
        ):
            check_flat(frame, "minimap")
        if problems:
            raise RuntimeError(f"UI frames do not use flat relief: {problems[:4]}")
        if flat_count < 40:
            raise RuntimeError(f"Too few visible UI frames were checked: {flat_count}")

        hud.set_world_stats(self.streaming.stats)
        inner = PANEL_WIDTH - 0.07
        world_width = text_width(hud.world_text.getText(), 0.028)
        if world_width > inner:
            raise RuntimeError(f"The HUD world line is too wide: {world_width:.3f} > {inner:.3f}")
        title_width = text_width(hud.title_text.getText(), 0.042)
        fps_width = text_width(WORST_CASE_FPS, 0.040)
        if title_width + fps_width + 0.07 > inner:
            raise RuntimeError("The HUD title and FPS lines overlap")
        for label, sample in (
            ("mission", WORST_CASE_MISSION),
            ("radio", "Radio: Neon 84  (N: next station)"),
        ):
            width = text_width(sample, 0.034)
            if width > inner:
                raise RuntimeError(f"The HUD {label} line is too wide: {width:.3f} > {inner:.3f}")
        speed_width = text_width("120 km/h", 0.14)
        if speed_width > SPEED_PANEL_WIDTH - 0.075:
            raise RuntimeError(f"The HUD speed readout is too wide: {speed_width:.3f}")
        controls_width = text_width(CONTROLS_LINE, hud.controls_scale)
        if controls_width > hud.controls_bar_width - 0.04:
            raise RuntimeError(
                f"The HUD controls line does not fit its bar: {controls_width:.3f} > "
                f"{hud.controls_bar_width - 0.04:.3f}"
            )
        if hud.controls_text.getText() != CONTROLS_LINE:
            raise RuntimeError("The HUD controls line text is wrong")
        if f"v{__version__}" not in hud.title_text.getText():
            raise RuntimeError("The HUD title has no version")
        max_tip = max(text_width(f"TIP  {tip}", TIP_SCALE) for tip in LOADING_TIPS)
        max_title = max(text_width(APP_NAME.upper(), TITLE_SCALE), max_tip)
        if max_title > 3.0:
            raise RuntimeError(f"The loading screen text is too wide: {max_title:.3f}")

        hud.set_visible(False)
        if any(not frame.isHidden() for frame in hud.panel_frames):
            raise RuntimeError("A HUD panel stayed visible while the HUD was hidden")
        if not hud.controls_text.isHidden() or not minimap.root.isHidden():
            raise RuntimeError("HUD pieces stayed visible while the HUD was hidden")
        hud.set_visible(True)
        if any(frame.isHidden() for frame in hud.panel_frames) or hud.controls_text.isHidden():
            raise RuntimeError("HUD panels stayed hidden while the HUD was shown")
        self.menus.hide_all()

        self._ui_test_info = {
            "loading_tips": len(LOADING_TIPS),
            "loading_stages_checked": 4,
            "flat_frames_checked": flat_count,
            "hud_panels": len(hud.panel_frames),
            "menu_rows_checked": sum(len(screen.rows) for _, screen in screens),
            "controls_scale": round(hud.controls_scale, 4),
            "max_loading_text_width": round(max_title, 3),
            "max_settings_value_half": round(max_value_half, 3),
        }

    def _run_mission_self_test(self) -> None:
        """Check delivery logic, records, mission marker, radio keys, and the run flow."""
        # 1) Pure delivery logic: targets, timer, pickup, dropoff, cash, timeout, cancel.
        focus = (3.0, -94.0)  # on a road lane near the spawn area
        rng = random.Random(MISSION_SEED)
        run = DeliveryRun()
        if run.active or run.state != IDLE:
            raise RuntimeError("A new delivery run is not idle")
        if not run.start(focus, rng) or run.state != PICKUP or not run.active:
            raise RuntimeError("Delivery run did not start at a pickup")
        dist = math.hypot(run.x - focus[0], run.y - focus[1])
        if not (FIRST_MIN_DISTANCE - 1e-6 <= dist <= FIRST_MAX_DISTANCE + 1e-6):
            raise RuntimeError(f"Pickup target is {dist:.1f} m from the car")
        if not is_on_road(run.x, run.y):
            raise RuntimeError("Pickup target is not on a road")
        if (
            abs(run.time_left - time_limit_for_distance(dist)) > 1e-6
            or not (MIN_TIME_LIMIT <= run.time_limit <= MAX_TIME_LIMIT)
        ):
            raise RuntimeError(f"Pickup timer is wrong: {run.time_left} for {dist:.1f} m")
        if run.start(focus, rng):
            raise RuntimeError("A second run started while one was active")
        if run.update(1.0, focus, rng) is not None:
            raise RuntimeError("The delivery run fired an event away from the target")
        if abs(run.time_left - (run.time_limit - 1.0)) > 1e-6:
            raise RuntimeError("The delivery timer did not count down by 1 second")
        outside = (run.x + TARGET_RADIUS + 0.5, run.y)
        if run.update(0.0, outside, rng) is not None or run.state != PICKUP:
            raise RuntimeError("The pickup ring is larger than 12 m")
        edge = (run.x - TARGET_RADIUS + 0.5, run.y)
        event = run.update(0.0, edge, rng)
        if event != "picked_up" or run.state != DROPOFF or run.last_result != "picked_up":
            raise RuntimeError(
                f"Reaching the pickup did not give a dropoff: {event}, {run.state}"
            )
        leg = math.hypot(run.x - edge[0], run.y - edge[1])
        if not (LEG_MIN_DISTANCE - 1e-6 <= leg <= LEG_MAX_DISTANCE + 1e-6):
            raise RuntimeError(f"Dropoff is {leg:.1f} m from the pickup")
        if not is_on_road(run.x, run.y):
            raise RuntimeError("Dropoff target is not on a road")
        if abs(run.time_left - time_limit_for_distance(leg)) > 1e-6:
            raise RuntimeError("Dropoff timer is wrong")
        if run.cash != 0 or run.deliveries != 0:
            raise RuntimeError("Cash or deliveries changed at pickup")

        # Finish the leg: reward from base, leg distance, and time left.
        dropoff_pos = (run.x, run.y)
        time_left_before = run.time_left
        event = run.update(0.0, dropoff_pos, rng)
        expected_reward = reward_for_leg(leg, time_left_before)
        if event != "delivered" or run.last_result != "delivered":
            raise RuntimeError(f"Reaching the dropoff did not deliver: {event}")
        if (
            run.cash != expected_reward
            or run.last_reward != expected_reward
            or run.deliveries != 1
        ):
            raise RuntimeError(
                f"Delivery reward is wrong: cash {run.cash}, expected {expected_reward}"
            )
        if run.best_cash != expected_reward:
            raise RuntimeError("Best cash did not follow the first delivery")
        if run.state != DROPOFF or not run.active:
            raise RuntimeError("A new dropoff did not follow the delivery")
        leg2 = math.hypot(run.x - dropoff_pos[0], run.y - dropoff_pos[1])
        if not (LEG_MIN_DISTANCE - 1e-6 <= leg2 <= LEG_MAX_DISTANCE + 1e-6):
            raise RuntimeError(f"The next dropoff is {leg2:.1f} m away")
        if abs(run.time_left - run.time_limit) > 1e-6:
            raise RuntimeError("The next dropoff timer did not reset")

        # A second delivery adds cash; the timer then runs out and ends the run.
        second_time = run.time_left
        run.update(0.0, (run.x, run.y), rng)
        expected_cash = expected_reward + reward_for_leg(leg2, second_time)
        if run.deliveries != 2 or run.cash != expected_cash or run.best_cash != expected_cash:
            raise RuntimeError(
                f"Second delivery is wrong: cash {run.cash}, expected {expected_cash}"
            )
        best = run.best_cash
        event = run.update(run.time_left + 0.01, focus, rng)
        if event != "timeout" or run.active or run.state != IDLE:
            raise RuntimeError("The delivery run did not end when the timer ran out")
        if run.time_left != 0.0 or run.last_result != "timeout":
            raise RuntimeError("The timed-out run kept time or a wrong result")
        if not run.start(focus, rng) or run.cash != 0 or run.deliveries != 0:
            raise RuntimeError("A new run did not reset cash and deliveries")
        if run.best_cash != best:
            raise RuntimeError("A new run did not keep the best cash")
        if not run.cancel() or run.active or run.last_result != "cancelled":
            raise RuntimeError("Cancel did not stop the run")
        if run.cancel():
            raise RuntimeError("Cancel worked on an idle run")
        if not (run.start(focus, rng) and run.best_cash == best):
            raise RuntimeError("Best cash did not survive a cancelled run")
        run.cancel()

        # Road target sampling: on the road and inside the requested ring.
        sampled = 0
        for spot in ((0.0, -20.0), (1350.0, -720.0), (-410.0, 880.0)):
            for _ in range(60):
                target = sample_road_target(rng, spot, 60.0, 180.0)
                if target is None:
                    raise RuntimeError("Road target sampling failed inside the ring")
                d = math.hypot(target[0] - spot[0], target[1] - spot[1])
                if not (60.0 - 1e-6 <= d <= 180.0 + 1e-6) or not is_on_road(*target):
                    raise RuntimeError("Sampled road target is off the road or out of the ring")
                sampled += 1
        if sample_road_target(rng, focus, 5000.0, 6000.0, attempts=30) is not None:
            raise RuntimeError("Road target sampling found an impossible point")

        # 2) Mission marker: ring, beacon spin and bob, kind switch, menu hide, clear.
        marker = self.mission_marker
        marker.set_enabled(True)
        marker.clear()
        if not marker.root.isHidden():
            raise RuntimeError("The mission marker is visible with no target")
        marker.show_target(12.5, -20.0, "pickup")
        if marker.root.isHidden():
            raise RuntimeError("The mission marker did not show a pickup target")
        if abs(marker.root.getX() - 12.5) > 1e-4 or abs(marker.root.getY() + 20.0) > 1e-4:
            raise RuntimeError("The mission marker is not at the target")
        if (
            marker._kind_nodes["pickup"].isHidden()
            or not marker._kind_nodes["dropoff"].isHidden()
        ):
            raise RuntimeError("The mission marker did not show the pickup ring only")
        ring_tris = count_triangles(marker.rings["pickup"])
        beacon_tris = count_triangles(marker.beacons["pickup"])
        if ring_tris != 24 * 12 or beacon_tris != 3 * 12:
            raise RuntimeError(
                f"Marker mesh triangle counts are wrong: {ring_tris}, {beacon_tris}"
            )
        beacon = marker.beacons["pickup"]
        z0, h0 = beacon.getZ(), beacon.getH()
        marker.update(0.5)
        z1, h1 = beacon.getZ(), beacon.getH()
        marker.update(0.5)
        z2, h2 = beacon.getZ(), beacon.getH()
        if (
            abs(((h1 - h0) % 360.0) - 45.0) > 1e-3
            or abs(((h2 - h1) % 360.0) - 45.0) > 1e-3
        ):
            raise RuntimeError("The marker beacon did not spin at 90 degrees per second")
        if abs(z1 - z0) < 1e-3 or abs(z2 - z1) < 1e-3:
            raise RuntimeError("The marker beacon did not bob")
        if max(z0, z1, z2) > 4.5 or min(z0, z1, z2) < 1.9:
            raise RuntimeError("The marker beacon bobbed out of range")
        marker.show_target(-30.0, 44.0, "dropoff")
        if (
            not marker._kind_nodes["pickup"].isHidden()
            or marker._kind_nodes["dropoff"].isHidden()
        ):
            raise RuntimeError("The mission marker did not switch to the dropoff ring")
        marker.set_enabled(False)
        if not marker.root.isHidden():
            raise RuntimeError("The mission marker stayed visible behind a menu")
        marker.set_enabled(True)
        if marker.root.isHidden():
            raise RuntimeError("The mission marker did not come back after the menu")
        marker.clear()
        if not marker.root.isHidden():
            raise RuntimeError("The mission marker did not clear")
        try:
            marker.show_target(0.0, 0.0, "unknown")
            raise RuntimeError("An unknown marker kind was accepted")
        except ValueError:
            pass

        # 3) Records file and the full mission flow through the app with real widgets.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            rec_path = tmp_dir / "unit_records.json"
            if load_records(rec_path) != Records():
                raise RuntimeError("A missing records file did not give zero scores")
            save_records(Records(best_cash=1234, best_deliveries=5), rec_path)
            loaded = load_records(rec_path)
            if loaded.best_cash != 1234 or loaded.best_deliveries != 5:
                raise RuntimeError(f"Records did not round-trip: {loaded}")
            if rec_path.with_name(rec_path.name + ".tmp").exists():
                raise RuntimeError("A temporary records file was left behind")
            bad_path = tmp_dir / "bad.json"
            bad_path.write_text(
                json.dumps({"best_cash": -50, "best_deliveries": "x"}), encoding="utf-8"
            )
            bad = load_records(bad_path)
            if bad.best_cash != 0 or bad.best_deliveries != 0:
                raise RuntimeError(f"Bad records were not clamped: {bad}")
            big_path = tmp_dir / "big.json"
            big_path.write_text(
                json.dumps({"best_cash": 999999999999, "best_deliveries": True}),
                encoding="utf-8",
            )
            big = load_records(big_path)
            if big.best_cash != MAX_SCORE or big.best_deliveries != 0:
                raise RuntimeError(f"Out-of-range records were not clamped: {big}")
            broken = tmp_dir / "broken.json"
            broken.write_text("{not json", encoding="utf-8")
            if load_records(broken) != Records():
                raise RuntimeError("A broken records file did not give zero scores")

            original_play = self.audio.play_effect
            played = []

            def record_play(name="click"):
                played.append(name)
                original_play(name)

            self.audio.play_effect = record_play
            original_records_file = self._records_file
            original_records = self.records
            original_mission = self.mission
            original_rng = self._mission_rng
            original_station = self.audio.station_index
            info = {}
            try:
                self._records_file = tmp_dir / "live_records.json"
                self.records = Records()
                self.mission = DeliveryRun()
                self._mission_rng = random.Random(MISSION_SEED)
                self._mission_text_cache = ""
                self.mission_marker.clear()
                self.audio.stop_music()
                self.shell = Shell(MENU)
                self.menus.show(MENU)
                self.input.clear()
                self.menus.main_screen.rows[0].button["command"]()  # Play
                if self.shell.state != PLAYING:
                    raise RuntimeError("Play did not start the drive for the mission check")

                # M starts a run: pickup target, marker, map dot, HUD text, radio line.
                self._on_mission_key()
                if not self.mission.active or self.mission.state != PICKUP:
                    raise RuntimeError("The M key did not start a delivery run")
                if (
                    self.mission_marker.root.isHidden()
                    or self.mission_marker.kind != "pickup"
                ):
                    raise RuntimeError("The pickup marker did not show in the world")
                if not self.hud.mission_text.getText().startswith("Delivery: pick up"):
                    raise RuntimeError(
                        f"Mission HUD text is wrong: {self.hud.mission_text.getText()!r}"
                    )
                if (
                    self.hud.radio_text.getText()
                    != "Radio: Vice FM  (N: next station)"
                ):
                    raise RuntimeError(
                        f"Radio HUD text is wrong: {self.hud.radio_text.getText()!r}"
                    )
                self._update_feedback(
                    0.0, CarInputs(), self.car.get_state(), self.streaming.stats
                )
                target_dot = self.hud.minimap.target_dot
                if target_dot.isHidden():
                    raise RuntimeError("The pickup target dot did not show on the map")

                # N switches the radio station and wraps around.
                self._on_next_station()
                if (
                    self.audio.station_name != "Neon 84"
                    or self.hud.radio_text.getText()
                    != "Radio: Neon 84  (N: next station)"
                ):
                    raise RuntimeError("The N key did not switch the radio station")
                self._on_next_station()
                if self.audio.station_name != "Vice FM":
                    raise RuntimeError("The radio did not wrap back to the first station")

                # Drive to the pickup: chime, dropoff target, marker, map dot, HUD.
                self.car.teleport(self.mission.x, self.mission.y, 0.0)
                self._update_mission(0.016, self.car.get_state().position)
                if self.mission.state != DROPOFF or self.mission.last_result != "picked_up":
                    raise RuntimeError("Reaching the pickup did not switch to a dropoff")
                if not played or played[-1] != "chime":
                    raise RuntimeError("The pickup did not play the chime")
                if self.mission_marker.kind != "dropoff" or self.mission_marker.root.isHidden():
                    raise RuntimeError("The dropoff marker did not show after the pickup")
                if abs(self.mission_marker.root.getX() - self.mission.x) > 1e-4:
                    raise RuntimeError("The marker did not move to the dropoff target")
                self._update_feedback(
                    0.016, CarInputs(), self.car.get_state(), self.streaming.stats
                )
                if target_dot.isHidden():
                    raise RuntimeError("The dropoff target dot did not show on the map")
                if not self.hud.mission_text.getText().startswith("Delivery: drop off"):
                    raise RuntimeError(
                        f"Dropoff HUD text is wrong: {self.hud.mission_text.getText()!r}"
                    )

                # Drive to the dropoff: cash, chime, saved best score, new dropoff.
                self.car.teleport(self.mission.x, self.mission.y, 0.0)
                self._update_mission(0.016, self.car.get_state().position)
                if self.mission.deliveries != 1 or self.mission.cash <= 0:
                    raise RuntimeError(f"The delivery did not pay cash: {self.mission.cash}")
                if not played or played[-1] != "chime":
                    raise RuntimeError("The delivery did not play the chime")
                if self.records.best_cash != self.mission.cash:
                    raise RuntimeError("The best cash record did not update")
                saved_records = json.loads(self._records_file.read_text(encoding="utf-8"))
                if saved_records.get("best_cash") != self.mission.cash:
                    raise RuntimeError(f"Best cash was not saved: {saved_records}")
                if self._records_file.with_name(
                    self._records_file.name + ".tmp"
                ).exists():
                    raise RuntimeError("A temporary records file was left behind")
                delivered_cash = self.mission.cash
                if self._mission_text_cache.find(f"Cash: ${delivered_cash}") < 0:
                    raise RuntimeError(f"Cash is missing from the HUD: {self._mission_text_cache!r}")

                # Pause hides the marker and freezes the timer; resume brings both back.
                timer_before = self.mission.time_left
                self._on_escape()
                if self.shell.state != PAUSED or not self.mission_marker.root.isHidden():
                    raise RuntimeError("Pause did not hide the mission marker")
                self._on_escape()
                if self.shell.state != PLAYING or self.mission_marker.root.isHidden():
                    raise RuntimeError("Resume did not show the mission marker again")
                if abs(self.mission.time_left - timer_before) > 1e-9:
                    raise RuntimeError("The mission timer ran while paused")

                # Let the timer run out: run ends, marker clears, HUD says time up.
                self.mission.time_left = 0.05
                far = (self.car.get_state().position.x + 600.0, self.car.get_state().position.y)
                self._update_mission(0.1, far)
                if self.mission.active or self.mission.last_result != "timeout":
                    raise RuntimeError("The delivery run did not end on a time out")
                if not self.mission_marker.root.isHidden():
                    raise RuntimeError("The mission marker stayed after a time out")
                if "time up" not in self.hud.mission_text.getText():
                    raise RuntimeError(
                        f"Time-up HUD text is wrong: {self.hud.mission_text.getText()!r}"
                    )
                self._update_feedback(
                    0.016, CarInputs(), self.car.get_state(), self.streaming.stats
                )
                if not target_dot.isHidden():
                    raise RuntimeError("The target dot stayed on the map after a time out")
                if self.records.best_cash != delivered_cash:
                    raise RuntimeError("Best cash was lost when the run timed out")

                # M also cancels an active run.
                self.car.reset()
                self._on_mission_key()
                if not self.mission.active:
                    raise RuntimeError("M did not start a second delivery run")
                self._on_mission_key()
                if self.mission.active or self.mission.last_result != "cancelled":
                    raise RuntimeError("M did not cancel the active delivery run")
                self._update_mission(0.016, self.car.get_state().position)
                if not self.mission_marker.root.isHidden():
                    raise RuntimeError("The marker stayed after cancelling the run")

                info = {
                    "targets_sampled": sampled,
                    "first_leg_m": round(dist, 2),
                    "first_delivery_cash": delivered_cash,
                    "records_best_cash": self.records.best_cash,
                    "radio_stations": self.audio.station_count,
                }
            finally:
                self.audio.play_effect = original_play
                self._records_file = original_records_file
                self.records = original_records
                self.mission = original_mission
                self._mission_rng = original_rng
                self._mission_text_cache = ""
                self.audio.stop_music()
                self.audio.set_station(original_station)
                self.mission_marker.clear()
                self.mission_marker.set_enabled(True)
                self.shell = Shell(MENU)
                self.menus.hide_all()
                self.hud.set_visible(True)
                self.input.clear()
                self.hud.set_mission_text("Delivery: press M to start   Best: $0")
                self.hud.set_radio_text("Radio: --")
                self.car.reset()
                self.streaming.preload(self.car.get_state().position)
                self.traffic.preload(
                    self.car.get_state().position, self.streaming.loaded_coords()
                )
                self.pedestrians.preload(
                    self.car.get_state().position, self.streaming.loaded_coords()
                )
        self._mission_test_info = info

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
            "renderer": self.renderer.mode,
            "renderer_requested": self.settings.renderer,
            "gl_version": list(self.renderer.gl_version),
            "graphics_detail": self.settings.graphics_detail,
            "lod_radius": self.streaming.lod_radius,
            "lod_chunks": self.streaming.stats.lod_chunks,
            "lod_visible": self.streaming.stats.lod_visible,
            "fog_far": round(self.renderer.fog_far, 1),
            "scene_triangles": self.scene.triangles,
            "chunks_loaded": self.streaming.stats.loaded,
            "buildings_loaded": self.streaming.stats.buildings,
            "traffic_cars": len(self.traffic.cars),
            "pedestrians": len(self.pedestrians.pedestrians),
            "radio_station": self.audio.station_name,
            "streaming_update_max_ms": round(self.streaming.max_update_ms, 3),
            "traffic_update_max_ms": round(self.traffic.max_update_ms, 3),
            "pedestrians_update_max_ms": round(self.pedestrians.max_update_ms, 3),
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
