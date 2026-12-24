# M1 Baseline: Test Scene and Render Budget

This file records the render baseline for Stage 2 (M1). Any later change that raises draw calls or triangle counts by 20% or more is a review point.

> Note: this page is the historical v0.2.0 baseline. The 1.1.0 rendering upgrade
> (shader pipeline, sky dome, detailed car GLB, jointed pedestrians, and lofted
> traffic) is documented with its new counts in
> [rendering-notes.md](rendering-notes.md).

## Scene contents (v0.2.0)

| Item | Source | Notes |
| --- | --- | --- |
| Sky | `setBackgroundColor` | Sunset color (0.98, 0.71, 0.58). No skybox. |
| Ground | One card, 300 × 300 m | Vertex color, no texture. |
| Car | `assets/models/car.glb` | Flat-shaded low-poly car, 656 triangles, 7 materials, 46 KB, no textures. |
| Lamp | 4 colored boxes | Procedural geometry. |
| Lights | 1 ambient + 1 directional | No shadows, no dynamic point lights. |
| Shader | Fixed-function pipeline | No custom shaders, no post-processing. |
| Overlay | 3 text lines | Stage line, help line, FPS and frame time. |

## Measured in the repository (Linux, no display)

These numbers come from loading the scene without a window (`--self-test` and a geometry count script):

| Measure | Value |
| --- | --- |
| Car triangles | 656 |
| Lamp triangles | 48 |
| Ground triangles | 2 |
| Total scene triangles | 706 |
| Car file size | 46,376 bytes |
| Textures | 0 |

## Frame time on the target laptop

Not recorded yet. This build machine has no display, so the frame time must be measured on the target laptop.

Steps on the target laptop:

1. Close other apps.
2. Run `GTA6LowEnd.exe --benchmark 30` at 1920 × 1200.
3. Open `%USERPROFILE%\.gta6lowend\benchmark.json`.
4. Copy `avg_frame_ms`, `median_frame_ms`, `max_frame_ms`, `avg_fps`, and the window size into the table below.

| Date | Machine | Window | Renderer | Avg frame ms | Median frame ms | Max frame ms | Avg FPS |
| --- | --- | --- | --- | --- | --- | --- | --- |
| (pending) | Intel Core 3 100U, integrated graphics, 8 GB RAM | 1920 × 1200 | OpenGL | | | | |

Target: 16.7 ms average frame time (60 FPS). If the target is not met, lower the resolution first.
