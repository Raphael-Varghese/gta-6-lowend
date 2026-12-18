# M6 Traffic Notes

Stage 7 (M6) adds lane-following traffic cars on the road graph. Code: `vice_city/traffic/road_graph.py` (lane graph and junction paths), `vice_city/traffic/vehicle_ai.py` (one lane-following car), `vice_city/traffic/spawner.py` (spawn, removal, car-following speed rule, low-poly car mesh), and wiring in `vice_city/app.py`.

## How it works

- **Road graph.** Roads sit on the 100 m grid: vertical roads at `x = i * 100`, horizontal roads at `y = j * 100`. An intersection node `(i, j)` is the crossing at `(i * 100, j * 100)`. Each road is 12 m wide.
- **Lanes.** Traffic drives on the right. A lane centre line is 3 m from the road centre line, on the right side of the travel direction. A straight lane leg starts 6 m after one intersection and ends 6 m before the next one, so it is 88 m long.
- **Junctions.** At each intersection a car goes straight (12 m, 55% chance), turns right (25%), or turns left (20%). A turn follows a quadratic curve with 16 line segments from the incoming lane end to the outgoing lane start. The curve stays inside the 12 x 12 m intersection. U-turns are not allowed. Turn choices use a random number stream seeded from `TRAFFIC_SEED = 20260719` and the system spawn stream, so a run is repeatable for the same seed and loaded chunk set.
- **Car movement.** A `TrafficCar` holds either a straight lane leg (`node`, `direction`, `s`) or a junction curve (`curve`, `curve_s`). It moves at its current speed, picks the next direction when it reaches the end of the 88 m leg, follows the junction path, and continues on the next lane. The scene node is updated once per frame with `setPosHpr`.
- **Speed.** Each car picks a cruise speed from 10 to 15 m/s (36 to 54 km/h). A car slows down when another traffic car is close ahead in the same lane: the check looks 14 m ahead with less than 1.8 m sideways offset, keeps a 5 m minimum centre gap, and eases speed at 4 m/s² up or 12 m/s² down.
- **Spawn.** At start and after a reset, traffic fills at once to `max_cars` (12). During play, at most one new car spawns every 0.5 s while the count is below 12. A spawn picks a loaded chunk, one of its four right-hand lanes (the chunk owns its west and south roads), and a point 12 to 76 m along the 88 m lane leg, away from junction curves. The point must be 55 to 130 m from the player and at least 16 m from every other traffic car. Spawned cars use only roads in loaded chunks.
- **Removal.** After movement, a car is removed when it is more than 190 m from the player or when the chunk that owns the road under it is not in the loaded chunk set. The 3x3 loaded grid is checked each frame. Removed cars call `removeNode` in the same update, so the traffic root has one child per active car. Cars left behind as the player drives forward are removed this way.
- **Look.** One traffic car is 11 boxes: body, cabin, window band, four wheels, two headlights, two taillights. That is 132 triangles in one mesh per car. There are 8 body colors. With 12 cars the traffic adds at most 1,584 triangles and 12 car nodes.
- **Physics.** Traffic cars are simple visual agents. They have no Bullet bodies or colliders. The player car can drive through them in this stage. Traffic cars only slow behind another traffic car in the same lane.
- **HUD and benchmark.** The HUD has a new line, `Traffic: N cars`, below the chunk and building line. `benchmark.json` now includes `traffic_cars` and `traffic_update_max_ms`.

## Budget

| Measure | Value |
| --- | --- |
| Maximum traffic cars | 12 |
| Traffic car mesh | 11 boxes, 132 triangles, one mesh |
| Maximum traffic triangles | 1,584 (12 cars) |
| Traffic scene nodes | up to 12 car nodes |
| Bullet bodies added by traffic | 0 |
| Traffic update cost, no spawn or removal | median 0.05 ms, p95 0.14 ms, max 1.5 ms (2,000 updates at 60 Hz) |
| Traffic update cost during a 10.8 km drive | median 0.053 ms, p95 0.108 ms, p99 0.399 ms |
| Fill to 12 cars at start or reset | median 2.5 ms, max 5.6 ms (50 fills) |
| Spawn ring | 55 to 130 m from the player |
| Despawn distance | 190 m, or when the road chunk unloads |
| Spawn spacing | at least 16 m |
| Spawn interval while below the cap | 0.5 s |

## Measured on Linux, no window

| Check | Result |
| --- | --- |
| `--self-test` | passes in about 4.3 s; three repeated runs all returned exit code 0 |
| Junction paths | 36 paths checked (3 nodes, 4 directions, straight/right/left): each starts at the incoming lane end, ends at the outgoing lane start, stays inside the 12 x 12 m intersection, and is not shorter than its chord; straight paths are 12 m |
| Spawn at `(0, -20)` | 12 cars; all on the right-hand lane (3 m offset), 55 to 130 m from the player, at least 16 m apart, on loaded road chunks and on the road |
| Short move check | 3 simulated seconds at 1/30 s steps with a wide loaded set: 12 cars stay active, each moves at least 30.48 m, largest single step 0.496 m (limit 0.55 m), no car leaves the road |
| Jump 400 m ahead | all old cars are removed on the first update; after 2 s, 4 new cars are near the player, on loaded road chunks |
| Preload fill at 9 focus points (centre, chunk corners, points near chunk edges) | 12 cars at every point, all on loaded road chunks and on the road |
| 10 s static updates at each of those 9 points | 10 to 12 cars active, traffic root children always equal to the active car count |
| 10.8 km drive at 36 m/s (5 minutes at 60 FPS, 0.6 m per frame, 18,000 frames) | 9 chunks loaded at all times; 3 to 12 traffic cars active, never 0; 577 spawned and 579 removed, 10 left at the end; 0 car-frames off the road; 0 car-frames on an unloaded road chunk; 89 junction turn events; largest car step 0.2498 m (15 m/s / 60 = 0.25 m); 195 static colliders at the end, equal to the expected sum; 10 traffic root children, equal to 10 active cars |
| 1-minute drive at 46 m/s (car top speed) | 3 to 12 cars active, mean 6.8, never 0; 0 car-frames off the road or on an unloaded chunk; largest car step 0.2498 m |

The 10.8 km drive had one traffic update outlier of 24.4 ms (and one of 4.1 ms in the 46 m/s drive). A separate run showed these spikes happen without a spawn, removal, or Python garbage collection in the update. They match operating-system scheduling pauses while the chunk worker thread builds chunks on the shared Linux VM. Typical updates stay well below 0.5 ms.

## Windows build check (GitHub Actions, v0.7.0)

| Check | Result |
| --- | --- |
| Python self-test on Windows (`python main.py --self-test`) | passed (6 s step time) |
| EXE build | passed |
| EXE self-test smoke test (`GTA6LowEnd.exe --self-test`) | passed (10 s step time) |
| Release | v0.7.0 published with `GTA6LowEnd.exe` (63,615,161 bytes) |

An earlier Windows run stalled in the EXE smoke test step before a timeout was in place. The workflow now runs the Python self-test on Windows first and limits the EXE smoke test to 180 seconds.

## Not checked

- Frame time and memory on the target laptop were not measured. Run `GTA6LowEnd.exe --benchmark 30` on the target laptop and look at `traffic_cars`, `traffic_update_max_ms`, `avg_frame_ms`, and `max_frame_ms`.
- The game was not viewed in a window (no display or OpenGL on the build machine). Check lane alignment, turns and lane changes at junctions, car colors and lights, the HUD traffic line, and whether spawns at 55 m are visible as pop-in.
- Traffic has no collision with the player car or with other traffic cars. Cars slow behind another car in the same lane, but crossing paths at junctions can overlap, and the player car can drive through a traffic car.
- The checks simulate traffic with a moving focus point. They do not update the car physics for the full 5 minutes; full car-physics checks are shorter and run separately in `--self-test`.
- Pedestrians and audio are not part of this stage.
