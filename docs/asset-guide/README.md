# Asset Guide

This file lists every asset under `assets/`. Add one row before a new asset enters the repository.

| File | Type | Source | License | Notes |
| --- | --- | --- | --- | --- |
| `assets/models/car.glb` | Model | Made by this project with `tools/make_car_glb.py` | MIT (same as this repository) | Low-poly test car: boxes and cylinders only, no textures. 46 KB, 656 triangles. |

## Assets made in code

These are not files under `assets/`, but are built at run time by this project's code and use the MIT license:

- Flat ground: `CardMaker` in `vice_city/render/scene.py`.
- Test lamp: colored boxes in `vice_city/render/scene.py` and `vice_city/render/shapes.py`.

## Rebuilding the car model

```bash
python tools/make_car_glb.py
```

The script rewrites `assets/models/car.glb` with the same geometry. Edit the script, not the `.glb` file directly.
