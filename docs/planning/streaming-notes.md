# M4 World Streaming Notes

Stage 5 (M4) replaces the single fixed block with a grid of streamed chunks. Code: `vice_city/world/chunk.py` (chunk template and data) and `vice_city/world/streaming.py` (loader, LOD, culling).

## How it works

- **Chunk grid.** Chunk `(i, j)` covers `x in [i*100, (i+1)*100]`, `y in [j*100, (j+1)*100]`. It owns the vertical road centred on its west edge (`x = i*100`), the horizontal road centred on its south edge (`y = j*100`), and the intersection at its south-west corner. Roads therefore tile without overlaps or gaps.
- **Chunk contents.** 12 m roads with yellow dashes, 3.5 m raised sidewalks, four 32 x 30 m buildings with window bands and roof caps, and twelve lamp posts. Building heights and colors shift with the chunk coordinate from a fixed palette and height list, so the city looks varied while staying hand-built.
- **Load area.** `load_radius = 1` loads a 3x3 grid around the chunk that holds the car. Set `load_radius = 2` for 5x5.
- **Background loading.** A worker thread runs `build_chunk_data` and `make_boxes`, which only build plain data and standalone meshes (no scene graph, no Bullet). The main thread drains finished chunks from a queue, attaches at most `max_attach_per_frame` (4) per frame, adds the Bullet colliders, and sets LOD and visibility.
- **Prefetch.** A ring of `prefetch_radius = 2` (5x5) is built ahead of time, so chunks that enter the 3x3 area on a border crossing are usually already built.
- **Fallback.** If the chunk under the car is not built yet, it is built inline so the car always has ground and colliders under it.
- **LOD switch.** Near mesh: roads, sidewalks, markings, buildings with window bands and roof caps, lamp posts (1,644 triangles). Far mesh: roads, sidewalks, plain building walls (132 triangles). Switch at 120 m from the car to the chunk centre, with a 5 m hysteresis band (near below 115 m, far above 125 m).
- **Distance culling.** Loaded chunks farther than `view_distance = 200 m` from the car are hidden. They still keep their colliders until they leave the load grid.
- **Unload.** Chunks outside the load grid are removed from the Bullet world and from the scene graph in the same frame.
- **Meshes.** `make_boxes` now writes one flat float array per vertex and uses `setNonindexedVertices`, so one chunk mesh builds in about 2.3 ms instead of 10.7 ms, and each chunk draws as one mesh per LOD.

## Budget

| Measure | Value |
| --- | --- |
| Chunks loaded (3x3) | 9 |
| Static Bullet colliders loaded | 180 (20 per chunk: 4 sidewalks, 4 buildings, 12 lamp posts) |
| Near chunk triangles | 1,644 |
| Far chunk triangles | 132 |
| Visible chunk triangles at spawn (4 near, 5 far) | 7,236 |
| Main-thread attach cost per chunk | about 0.5 ms (colliders only; mesh built in worker) |

## Measured on Linux, no window

| Check | Result |
| --- | --- |
| 3x3 preload at spawn | 111 ms total (worker builds 9 chunks; first update inline builds the centre chunk at 3.2 ms) |
| LOD counts, focus at chunk centre (50, 50) | 9 loaded: 5 near, 4 far, 0 culled |
| LOD counts, focus at chunk corner (0, 0) | 9 loaded: 4 near, 4 far, 1 culled (corner chunk at 212 m) |
| Drive 250 m at 36 m/s (417 frames, 0.6 m per frame), streaming updated each frame | median update 0.10 ms, p95 0.14 ms, max 3.1 ms; at most 3 chunks attached in one frame; 0 frames with fewer than 9 chunks loaded |
| Colliders after driving and unloading | 180 loaded colliders, old ones removed |
| 5x5 option (`load_radius=2`) | 25 loaded, 4 near, 10 far, 11 culled, 500 colliders; preload 224 ms; first update 18.3 ms (attaches 4 chunks) |
| `--self-test` | passes in about 0.9 s |

## Not checked

- Frame time and memory on the target laptop were not measured. Run `GTA6LowEnd.exe --benchmark 30` and look at `avg_frame_ms`, `max_frame_ms`, and `streaming_update_max_ms` in `benchmark.json`.
- Streamed chunks were not viewed in a window (no display or OpenGL on the build machine). Road tiling, LOD pop at 120 m, and the prefetch behaviour need a look on the target laptop.
- The 5x5 option is available but not enabled; its first update can exceed one 60 FPS frame (18.3 ms in the test), so lower `max_attach_per_frame` before using it.
- Each near chunk mesh has 4,932 non-indexed vertices (about 197 KB). With 9 loaded chunks that is about 2 MB of vertex data, but memory was not measured on the target laptop.
