# M5 Procedural City Notes

Stage 6 (M5) adds a seeded procedural city layout over the streamed chunks. Code: `vice_city/world/city_generator.py` (seeded lot layout) and `vice_city/world/chunk.py` (turns lots into mesh boxes and Bullet colliders).

## How it works

- **Seed.** `CITY_SEED = 20260718` is the world seed. `StreamingWorld` passes the seed to every chunk build, so all chunks use the same world seed. Change the seed to get a different city.
- **Per-chunk random stream.** Chunk `(i, j)` gets its own `random.Random` seeded from the string `"<seed>:<i>:<j>"`. The same chunk always gets the same buildings on every run and on every machine. Different chunks get different layouts, and a different world seed changes the layout.
- **Block interior.** The block area inside the sidewalks is 81 x 81 m (`x` and `y` offsets from 9.5 m to 90.5 m). It is split into a 2 x 2 grid of 40.5 m lots.
- **Lots.** Each lot holds either one building, two narrower buildings side by side along the lot's long axis (35% chance), or an open low plaza 1.2 m high (7% chance). Every footprint keeps a 1.5 m gap to the sidewalk and to the lot edge, so buildings never touch the sidewalk and never overlap.
- **Heights.** Building height falls with distance from the city centre (the origin): about 10 to 24 m near the edge of the downtown area and about 16 to 68 m near the origin, with a tower stretch (1.2 to 1.6 times) applied with 15% chance away from downtown and up to 40% chance near downtown. Heights are capped at 90 m.
- **Look.** Each building picks a colour from the 8-colour pastel palette. Window bands sit on the two facades that face the nearest roads. Window bands are capped at 9 per facade (about 32 m of windows) so tall towers do not grow the near mesh without limit.
- **Roads and lamps** stay fixed per chunk: 12 m roads with dashed centre lines, raised sidewalks, and twelve lamp posts.
- **Streaming** is unchanged: 3x3 loaded grid, 5x5 prefetch, background worker, at most 4 attaches per frame, near/far LOD at 120 m, distance culling at 200 m.
- **Colliders.** A building gets one box collider (footprint and height plus the 0.6 m roof cap). A plaza gets one low box collider. Roads, sidewalks and lamps are unchanged. The collider count per chunk now varies with the layout.

## Budget

| Measure | Value |
| --- | --- |
| Chunks loaded (3x3) | 9 |
| Buildings per chunk | 2 to 7 (average about 5 in a 11 x 11 chunk sample) |
| Plazas | about 1 in 14 lots |
| Static colliders per chunk | 20 to 23 (4 sidewalks, 12 lamps, 4 to 7 buildings/plazas) |
| Near chunk triangles | about 1,692 to 2,724 (worst case found in a 41 x 41 chunk sample) |
| Far chunk triangles | 132 to 180 (roads, sidewalks, building boxes) |
| Full chunk build (data plus both meshes) | median 2.5 ms, max 2.9 ms (worker thread) |
| HUD | adds the building count of the loaded chunks |

## Measured on Linux, no window

| Check | Result |
| --- | --- |
| `--self-test` | passes in about 4.8 s |
| 9 x 9 chunks around the origin | 81 distinct designs in 81 chunks; 2 to 7 buildings per chunk; 270 distinct heights |
| Determinism | same chunk and seed give identical layout and chunk data; another seed gives a different layout |
| Building bounds over 9 x 9 chunks | every lot stays inside the block interior with at least 1.5 m to the sidewalk; no two lots overlap |
| 10.8 km drive along the road at x = 0 (2160 updates of 5 m, 5 minutes at 36 m/s) | 9 chunks loaded at all times; at most 16 prefetched chunks ready; at most 7 pending requests; at most 3 attaches in one update; 4.8 ms max update time; 0 frames with fewer than 9 chunks loaded; at final point 9 chunks, 46 buildings, colliders equal to the expected sum |
| Building collision self-test | drives east from the road into the west wall of a generated building and stops before the wall |

## Not checked

- Frame time and memory on the target laptop were not measured. The near chunk mesh is larger than in v0.5.0 (up to about 2,724 triangles instead of 1,644 at the tower-dense centre), so run `GTA6LowEnd.exe --benchmark 30` on the target laptop and look at `avg_frame_ms`, `max_frame_ms`, `buildings_loaded`, and `streaming_update_max_ms`.
- The city was not viewed in a window (no display or OpenGL on the build machine). Building variety, gaps between buildings, plazas, tower heights, and LOD pop need a look on the target laptop.
- The 5-minute drive check streams a moving focus point along a straight road; it does not simulate the car physics for the full 5 minutes. Car physics is checked separately in `--self-test` for shorter runs.
