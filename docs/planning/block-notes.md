# M3 City Block Notes

Stage 4 (M3) added one hand-built city block in `vice_city/world/block.py`. It was one fixed chunk; stage 5 (M4) replaced it with `vice_city/world/chunk.py` and `vice_city/world/streaming.py`. This file stays as the M3 record.

## Layout (metres, +Y north)

| Part | Position | Notes |
| --- | --- | --- |
| Main road | x in [-6, 6], y in [-70, 80] | 12 m wide, top at z = 0, matches the Bullet ground plane |
| Cross road | y in [34, 46], x in [-50, 50] | 12 m wide, split at the main road so the road meshes do not overlap |
| Center lines | both roads | Yellow dashes, 2.8 m long, 2.2 m gap; skipped at the intersection |
| Sidewalks | 3.5 m wide, 0.15 m high | 8 strips along both roads, top at z = 0.15 |
| Buildings | west side x in [-27.5, -9.5], east side x in [9.5, 27.5] | 8 boxes, heights 14 to 34 m, flat roof cap, window bands on road-facing sides |
| Lamp posts | 20 poles | 12 along the main road, 8 along the cross road; arm points over the road |
| Car spawn | (0, -20), heading 0 | On the main road, south of the intersection |

## Render and physics budget

| Measure | Value |
| --- | --- |
| Block triangles | 2,400 |
| Car + block + ground total triangles | 3,058 |
| Block draw calls (meshes) | 4 (surfaces, markings, buildings, lamps) |
| Static Bullet colliders | 36 (8 sidewalks, 8 buildings, 20 lamp poles) |
| Textures | 0 |

## Headless checks (Linux, no window)

Driving tests from `--self-test` step the real Bullet world at 1/60 s:

| Check | Result |
| --- | --- |
| Car settles at spawn | (0, -20, 0.821) |
| Drive west into the amber building (wall at x = -9.5) | Climbs the 0.15 m curb, stops at x = -7.45 (front at the wall), speed 0.1 m/s, body rises to z = 0.98 on the sidewalk |
| Drive east into the lamp pole at (6.4, -8) | Stops at x = 4.22 (front at the pole), speed 0.1 m/s |
| Driving, braking, handbrake, steering, reset | Same results as M2 (see `driving-notes.md`) |

## Not checked

- The block was not viewed in a window. The build machine has no display or OpenGL library. Layout, colors, window bands, and the camera view need a look on the target laptop.
- Frame time with the block loaded was not measured; run `GTA6LowEnd.exe --benchmark 30` on the target laptop.
- Only the block is present. Driving past the edges of the block leaves the city and returns to the flat ground.
