"""Build the original player car model and write it as assets/models/car.glb.

The car is made only from triangles written by this project's own code
(`vice_city/render/vehicle_mesh.py`), so the project owns it under the same
MIT license as the code. Geometry uses vertex colours only: no textures, no
normal maps, and no PBR material inputs are needed to draw it.

Node layout in the GLB (loaded as Z-up: +X right, +Y forward, +Z up):

    PlayerCar
      Body                       body, glass, lights, trim, wing
      Wheel_FL, Wheel_FR         front wheels (steer and spin in game)
      Wheel_RL, Wheel_RR         rear wheels (spin in game)

Each wheel node sits at its hub center, so rotating the node spins the wheel.
Run it again after a change:

    python tools/make_car_glb.py
"""

from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vice_city.render.vehicle_mesh import PLAYER_BODY, build_player_car_parts  # noqa: E402

MATERIALS = [
    {
        "name": "paint",
        "pbrMetallicRoughness": {
            "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
            "metallicFactor": 0.0,
            "roughnessFactor": 0.6,
        },
    }
]


def _to_gltf(point):
    """Panda Z-up (X right, Y forward, Z up) -> glTF Y-up (X right, Y up, Z back)."""
    x, y, z = point
    return (float(x), float(z), float(-y))


def _triangle_normals(p0, p1, p2):
    ax, ay, az = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    bx, by, bz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
    nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
    length = (nx * nx + ny * ny + nz * nz) ** 0.5
    if length < 1e-12:
        return (0.0, 1.0, 0.0)
    return (nx / length, ny / length, nz / length)


def _expand(tris):
    """Convert flat-colored Panda triangles to glTF-space per-vertex arrays."""
    positions, normals, colors = [], [], []
    for p0, p1, p2, color in tris:
        gp = [_to_gltf(p) for p in (p0, p1, p2)]
        normal = _triangle_normals(*gp)
        for p in gp:
            positions.append(p)
            normals.append(normal)
            colors.append((float(color[0]), float(color[1]), float(color[2]), float(color[3])))
    return positions, normals, colors


def build_glb(body_color=PLAYER_BODY) -> tuple[bytes, dict]:
    """Return the GLB bytes and a small summary of the generated model."""
    parts = build_player_car_parts(body_color)
    blob = bytearray()
    buffer_views = []
    accessors = []
    meshes = []

    def add_view(data: bytes, target: int) -> int:
        while len(blob) % 4:
            blob.append(0)
        offset = len(blob)
        blob.extend(data)
        buffer_views.append(
            {"buffer": 0, "byteOffset": offset, "byteLength": len(data), "target": target}
        )
        return len(buffer_views) - 1

    def add_accessor(view: int, component_type: int, count: int, kind: str, minmax=None) -> int:
        entry = {
            "bufferView": view,
            "componentType": component_type,
            "count": count,
            "type": kind,
        }
        if minmax is not None:
            entry["min"], entry["max"] = minmax
        accessors.append(entry)
        return len(accessors) - 1

    def make_mesh(name: str, tris) -> int:
        positions, normals, colors = _expand(tris)
        if not positions:
            raise ValueError(f"Mesh {name} has no triangles")
        pos_view = add_view(b"".join(struct.pack("<3f", *p) for p in positions), 34962)
        nrm_view = add_view(b"".join(struct.pack("<3f", *n) for n in normals), 34962)
        col_view = add_view(b"".join(struct.pack("<4f", *c) for c in colors), 34962)
        mins = [min(p[k] for p in positions) for k in range(3)]
        maxs = [max(p[k] for p in positions) for k in range(3)]
        pos_acc = add_accessor(pos_view, 5126, len(positions), "VEC3", (mins, maxs))
        nrm_acc = add_accessor(nrm_view, 5126, len(normals), "VEC3")
        col_acc = add_accessor(col_view, 5126, len(colors), "VEC4")
        meshes.append(
            {
                "name": name,
                "primitives": [
                    {
                        "attributes": {"POSITION": pos_acc, "NORMAL": nrm_acc, "COLOR_0": col_acc},
                        "material": 0,
                    }
                ],
            }
        )
        return len(meshes) - 1

    body_mesh = make_mesh("PlayerBody", parts["body"])
    wheel_mesh = make_mesh("PlayerWheel", parts["wheel"])

    nodes = [
        {"name": "PlayerCar", "children": [1] + [2 + i for i in range(len(parts["wheel_centers"]))]},
        {"name": "Body", "mesh": body_mesh},
    ]
    for name, center in parts["wheel_centers"]:
        nodes.append({"name": name, "mesh": wheel_mesh, "translation": list(_to_gltf(center))})

    while len(blob) % 4:
        blob.append(0)
    gltf = {
        "asset": {"version": "2.0", "generator": "tools/make_car_glb.py"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": MATERIALS,
        "buffers": [{"byteLength": len(blob)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
    }
    gltf_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(gltf_bytes) % 4:
        gltf_bytes += b" "

    total = 12 + 8 + len(gltf_bytes) + 8 + len(blob)
    out = bytearray()
    out.extend(struct.pack("<4sII", b"glTF", 2, total))
    out.extend(struct.pack("<II", len(gltf_bytes), 0x4E4F534A))  # JSON chunk
    out.extend(gltf_bytes)
    out.extend(struct.pack("<II", len(blob), 0x004E4942))  # BIN chunk
    out.extend(blob)
    summary = {
        "triangles": parts["triangles"],
        "body_triangles": len(parts["body"]),
        "wheel_triangles": len(parts["wheel"]),
        "wheels": [name for name, _center in parts["wheel_centers"]],
        "vertices": len(parts["body"]) * 3 + len(parts["wheel_centers"]) * len(parts["wheel"]) * 3,
    }
    return bytes(out), summary


def main() -> None:
    out_path = ROOT / "assets" / "models" / "car.glb"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    data, summary = build_glb()
    out_path.write_bytes(data)
    print(
        f"Wrote {out_path} ({len(data)} bytes, {summary['triangles']} triangles: "
        f"body {summary['body_triangles']}, 4 wheels x {summary['wheel_triangles']})"
    )


if __name__ == "__main__":
    main()
