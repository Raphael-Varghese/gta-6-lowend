"""Render pipeline: a small GLSL 1.20 scene shader, or plain fixed-function lights.

The game never needs PBR, normal maps, or textures to draw the world:

- "shader" mode uses `shaders/tint.vert.glsl` and `shaders/tint.frag.glsl`
  with vertex colours and world-space lighting. GLSL 1.20 works on any GPU
  with OpenGL 2.1 or newer, including software renderers.
- "classic" mode uses Panda3D's fixed-function pipeline: vertex colours,
  ambient + directional lights, and built-in linear fog. It works even when
  shaders are unavailable (OpenGL 1.x) or when shader files cannot be loaded.

`SceneRenderer` chooses the mode from the saved setting and the OpenGL
version, applies the shader or fog to the scene root, and falls back to
"classic" when a shader cannot be loaded. Fog range follows the draw distance.
"""

from __future__ import annotations

from pathlib import Path

from panda3d.core import Filename, Fog, NodePath, Shader, Vec3

from ..paths import project_root
from ..settings import (
    RENDERER_AUTO,
    RENDERER_CLASSIC,
    RENDERER_LABELS,
    RENDERER_MODES,
    RENDERER_SHADER,
)

# Works from source (repo/vice_city/render/shaders) and from the packaged EXE
# (the PyInstaller spec copies the shader folder to _MEIPASS/vice_city/render/shaders).
SHADER_DIR = project_root() / "vice_city" / "render" / "shaders"
VERTEX_SHADER = "tint.vert.glsl"
FRAGMENT_SHADER = "tint.frag.glsl"

# Sun and sky palette shared by the shader inputs, the classic lights, and the sky dome.
SUN_DIRECTION = Vec3(-0.45, 0.55, 0.24)  # points from the ground toward the sun
SUN_DIRECTION.normalize()
SHADER_SUN_COLOR = (0.95, 0.72, 0.52)
SHADER_AMBIENT_COLOR = (0.42, 0.40, 0.56)
CLASSIC_SUN_COLOR = (1.0, 0.80, 0.62)
CLASSIC_AMBIENT_COLOR = (0.50, 0.46, 0.60)
RIM_COLOR = (1.0, 0.56, 0.64)
SPEC_STRENGTH = 0.30
FOG_COLOR = (1.0, 0.64, 0.46, 1.0)  # matches the horizon band of the sky dome
SKY_LOW = (1.0, 0.47, 0.48, 1.0)
SKY_MID = (0.78, 0.38, 0.62, 1.0)
SKY_HIGH = (0.40, 0.29, 0.62, 1.0)
SKY_ZENITH = (0.14, 0.12, 0.36, 1.0)
SKY_BELOW = (0.40, 0.27, 0.42, 1.0)


def supported_gl_major_minor(gl_major: int, gl_minor: int) -> bool:
    """Return True when the OpenGL version can run the GLSL 1.20 scene shader (2.1+)."""
    major, minor = int(gl_major), int(gl_minor)
    return major > 2 or (major == 2 and minor >= 1)


def renderer_mode_for(requested: str, gl_major: int = 0, gl_minor: int = 0) -> str:
    """Choose 'shader' or 'classic' for a requested renderer setting.

    - classic: always fixed-function.
    - shader: used when the driver is GL 2.1+, or when the version is unknown
      (headless checks and unusual drivers); `SceneRenderer` still falls back
      to classic if the shader files cannot be loaded.
    - auto: shader on GL 2.1+, classic otherwise.
    """
    if requested == RENDERER_CLASSIC:
        return RENDERER_CLASSIC
    if requested not in RENDERER_MODES:
        requested = RENDERER_AUTO
    major, minor = int(gl_major), int(gl_minor)
    if major == 0 and minor == 0:
        return RENDERER_SHADER if requested == RENDERER_SHADER else RENDERER_CLASSIC
    supported = supported_gl_major_minor(major, minor)
    if requested == RENDERER_AUTO:
        return RENDERER_SHADER if supported else RENDERER_CLASSIC
    return RENDERER_SHADER if supported else RENDERER_CLASSIC


def load_scene_shader(
    vertex_path: Path | str | None = None,
    fragment_path: Path | str | None = None,
) -> Shader:
    """Load the GLSL scene shader from files. Raises on a missing file."""
    vertex = Path(vertex_path) if vertex_path is not None else SHADER_DIR / VERTEX_SHADER
    fragment = Path(fragment_path) if fragment_path is not None else SHADER_DIR / FRAGMENT_SHADER
    if not vertex.is_file():
        raise FileNotFoundError(f"Missing shader file: {vertex}")
    if not fragment.is_file():
        raise FileNotFoundError(f"Missing shader file: {fragment}")
    # Filename.fromOsSpecific is needed for Windows drive paths ("D:\\..."); a raw
    # string makes Panda's shader loader fail to find the file on Windows.
    shader = Shader.load(
        Shader.SL_GLSL,
        Filename.fromOsSpecific(str(vertex.resolve())),
        Filename.fromOsSpecific(str(fragment.resolve())),
    )
    if shader is None:
        raise RuntimeError(f"Could not load scene shader files: {vertex.name}, {fragment.name}")
    if shader.getErrorFlag():
        raise RuntimeError(f"Scene shader reported an error: {vertex.name}, {fragment.name}")
    return shader


def detect_gl_version(showbase) -> tuple[int, int]:
    """Return the OpenGL (major, minor) version, or (0, 0) when there is no window."""
    win = getattr(showbase, "win", None)
    if win is None:
        return (0, 0)
    try:
        gsg = win.getGsg()
        if gsg is None:
            return (0, 0)
        return (int(gsg.getDriverVersionMajor()), int(gsg.getDriverVersionMinor()))
    except Exception:
        return (0, 0)


def fog_range_for(draw_distance, lod_distance=None) -> tuple[float, float]:
    """Fog starts at 35% of the draw distance and is opaque at the farthest drawn distance.

    `lod_distance` is the reach of the distant LOD ring in metres. When it is
    set, fog stays see-through past the near draw distance until the far edge
    of the LOD ring, so distant tiles fade into the horizon. Without a LOD
    ring the fog is opaque at the draw distance itself (the 1.1.0 behaviour).
    """
    distance = max(60.0, float(draw_distance))
    far = distance
    if lod_distance is not None and float(lod_distance) > 0.0:
        far = max(far, float(lod_distance))
    near = max(25.0, distance * 0.35)
    if near > far * 0.8:
        near = far * 0.8
    return (near, far)


class SceneRenderer:
    """Applies the scene shader or classic lights + fog to a scene root node."""

    def __init__(
        self,
        root: NodePath,
        requested: str = RENDERER_AUTO,
        gl_version: tuple[int, int] = (0, 0),
        shader_loader=None,
    ) -> None:
        self.root = root
        self.requested = requested if requested in RENDERER_MODES else RENDERER_AUTO
        self.gl_version = (int(gl_version[0]), int(gl_version[1]))
        self._shader_loader = shader_loader or load_scene_shader
        self.mode = RENDERER_CLASSIC
        self.shader: Shader | None = None
        self.fog: Fog | None = None
        self.fallback_reason = ""
        self.draw_distance = 200.0
        self.lod_distance = 0.0
        self.fog_near = 0.0
        self.fog_far = 0.0
        self._decide()
        self.apply()

    # -- mode selection ----------------------------------------------------

    def _decide(self) -> None:
        self.fallback_reason = ""
        self.shader = None
        mode = renderer_mode_for(self.requested, *self.gl_version)
        if mode == RENDERER_SHADER:
            try:
                self.shader = self._shader_loader()
            except Exception as exc:  # missing or unreadable shader files: keep working
                mode = RENDERER_CLASSIC
                self.fallback_reason = f"Shader could not load: {exc}"
        self.mode = mode

    def set_requested(self, requested: str, gl_version: tuple[int, int] | None = None) -> None:
        """Change the requested renderer mode, re-apply it, and clear old inputs."""
        old_shader = self.shader
        self.requested = requested if requested in RENDERER_MODES else RENDERER_AUTO
        if gl_version is not None:
            self.gl_version = (int(gl_version[0]), int(gl_version[1]))
        self._decide()
        if old_shader is not None and self.shader is not old_shader:
            for name in (
                "sun_dir",
                "sun_color",
                "ambient_color",
                "rim_color",
                "fog_color",
                "fog_near",
                "fog_far",
                "camera_pos",
                "spec_strength",
            ):
                self.root.clearShaderInput(name)
        self.apply()

    @property
    def mode_label(self) -> str:
        """Short name of the active mode for the HUD and benchmark file."""
        return RENDERER_LABELS.get(self.mode, self.mode)

    @property
    def requested_label(self) -> str:
        return RENDERER_LABELS.get(self.requested, self.requested)

    # -- application -------------------------------------------------------

    def apply(self) -> None:
        """Put the shader or the classic fog on the scene root for the current mode."""
        if self.mode == RENDERER_SHADER and self.shader is not None:
            self.root.clearFog()
            self.fog = None
            self.root.setShader(self.shader)
            self._apply_static_inputs()
            self.set_fog_range(self.draw_distance, self.lod_distance or None)
        else:
            self.root.clearShader()
            fog = Fog("scene_fog")
            fog.setColor(*FOG_COLOR[:3])
            self.fog = fog
            self.root.setFog(fog)
            self.set_fog_range(self.draw_distance, self.lod_distance or None)

    def _apply_static_inputs(self) -> None:
        root = self.root
        root.setShaderInput("sun_dir", SUN_DIRECTION)
        root.setShaderInput("sun_color", Vec3(*SHADER_SUN_COLOR))
        root.setShaderInput("ambient_color", Vec3(*SHADER_AMBIENT_COLOR))
        root.setShaderInput("rim_color", Vec3(*RIM_COLOR))
        root.setShaderInput("fog_color", Vec3(*FOG_COLOR[:3]))
        root.setShaderInput("spec_strength", SPEC_STRENGTH)

    def set_fog_range(self, draw_distance, lod_distance=None) -> None:
        """Set the fog start and full-fog points from the draw distance and LOD ring reach."""
        self.draw_distance = max(60.0, float(draw_distance))
        lod = max(0.0, float(lod_distance)) if lod_distance is not None else 0.0
        self.lod_distance = lod
        self.fog_near, self.fog_far = fog_range_for(self.draw_distance, lod or None)
        self._write_fog()

    def _write_fog(self) -> None:
        """Push the stored fog range to the active shader inputs or classic Fog node."""
        if self.mode == RENDERER_SHADER and self.shader is not None:
            self.root.setShaderInput("fog_near", self.fog_near)
            self.root.setShaderInput("fog_far", self.fog_far)
        elif self.fog is not None:
            self.fog.setColor(*FOG_COLOR[:3])
            self.fog.setLinearRange(self.fog_near, self.fog_far)

    def update(self, camera_position) -> None:
        """Pass the camera position to the shader once per frame (for specular and fog)."""
        if self.mode == RENDERER_SHADER and self.shader is not None:
            self.root.setShaderInput(
                "camera_pos",
                Vec3(float(camera_position[0]), float(camera_position[1]), float(camera_position[2])),
            )


def node_uses_shader(np: NodePath) -> bool:
    """Return True when `np` (or a parent) draws with a shader; False in classic mode."""
    from panda3d.core import ShaderAttrib

    attrib = np.getNetState().getAttrib(ShaderAttrib)
    return attrib is not None and attrib.getShader() is not None
