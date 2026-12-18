# M2 Driving Notes

Stage 3 (M2) adds the Bullet raycast car, keyboard input, and the follow camera. All handling numbers are in `vice_city/vehicle/tuning.py`.

## Car setup

| Item | Value |
| --- | --- |
| Chassis | Box, 1.70 × 4.10 × 1.00 m, mass 1150 kg |
| Wheels | 4 raycast wheels, radius 0.36 m, rest length 0.40 m (Bullet default) |
| Drive | Rear-wheel drive, engine force 3000 N per rear wheel |
| Brakes | 85 on all wheels; rolling brake 8 when coasting |
| Handbrake | 70 on the rear wheels, rear grip cut from 2.4 to 1.1 |
| Steering | 0.55 rad at low speed, less lock at speed, 3.0 rad/s toward target |
| Physics step | Fixed 1/60 s, up to 5 steps per frame |
| Spawn | (0, 0), heading 0 (+Y forward), chassis centre at 0.82 m |

## Headless simulation results (Linux, no window)

The `--self-test` run and the tuning script step the same physics world and measure:

| Check | Result |
| --- | --- |
| Rest height after settle | 0.818 m (visual model offset by 0.82 m) |
| Throttle 5 s from rest | 71.7 km/h, 54 m travelled |
| Throttle 15 s | 135 km/h |
| Coast 3 s from 72 km/h | 62.7 km/h |
| Brake from 63 km/h for 1.2 s | 24.4 km/h; full stop about 1.7 s |
| Reverse after stopping | 8.1 m/s (about 29 km/h) |
| Steer right, throttle 3 s | heading -2.4 rad, x +0.49 m (turns right) |
| Steer left, throttle 3 s | heading +2.4 rad, x -0.49 m (turns left) |
| Handbrake + steer right 1 s from 60 km/h | 38 km/h, heading -1.3 rad |
| Full throttle + full right steer 10 s | 112 km/h, heading -14.1 rad, roll/pitch under 0.5° |
| Idle 5 s | stays at spawn, speed 0 |

## Not checked

- The driving feel (acceleration, steering, suspension bounce, camera lag) was not tested in a window or on the target laptop, because the build machine has no display or OpenGL.
- The car does not collide with the lamp. The lamp is visual only for now.
- The wheels are part of the car model, so they do not spin or steer visually yet.
- There is no driving test in the GitHub workflow beyond `--self-test`.
