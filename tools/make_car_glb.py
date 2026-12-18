"""Build the original low-poly test car and write it as assets/models/car.glb.

The model is made only from boxes and cylinders written by this script, so the
project owns it under the same MIT license as the code. Run it again after a
change:

    python tools/make_car_glb.py
"""

from __future__ import annotations

import json
import struct
from pathlib import Path

# glTF coordinates: +Y is up, +Z points to the back of the car, so the front
# of the car is at -Z. Panda3D converts this to Z-up with the front at +Y.

MATERIALS = [
    ("body", (0.95, 0.24, 0.50, 1.0), 0.0, 0.45),
    ("trim", (0.12, 0.12, 0.14, 1.0), 0.0, 0.70),
    ("glass", (0.10, 0.17, 0.25, 1.0), 0.0, 0.15),
    ("tire", (0.04, 0.04, 0.05, 1.0), 0.0, 0.90),
    ("rim", (0.78, 0.80, 0.84, 1.0), 0.6, 0.30),
    ("headlight", (1.0, 0.94, 0.72, 1.0), 0.0, 0.30),
    ("taillight", (0.90, 0.10, 0.12, 1.0), 0.0, 0.30),
]
MAT_INDEX = {name: i for i, (name, *_rest) in enumerate(MATERIALS)}


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _quad(parts, mat, p0, p1, p2, p3, normal):
    """Add a flat quad. Flip the winding if it does not face `normal`."""
    if _dot(_cross(_sub(p1, p0), _sub(p2, p0)), normal) < 0:
        p1, p3 = p3, p1
    verts = [p0, p1, p2, p3]
    base = len(parts[mat]["positions"])
    parts[mat]["positions"].extend(verts)
    parts[mat]["normals"].extend([normal] * 4)
    parts[mat]["indices"].extend([base, base + 1, base + 2, base, base + 2, base + 3])


def add_box(parts, mat, center, size):
    cx, cy, cz = center
    hx, hy, hz = size[0] / 2, size[1] / 2, size[2] / 2
    x0, x1 = cx - hx, cx + hx
    y0, y1 = cy - hy, cy + hy
    z0, z1 = cz - hz, cz + hz
    _quad(parts, mat, (x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1), (1, 0, 0))
    _quad(parts, mat, (x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0), (-1, 0, 0))
    _quad(parts, mat, (x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0), (0, 1, 0))
    _quad(parts, mat, (x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1), (0, -1, 0))
    _quad(parts, mat, (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), (0, 0, 1))
    _quad(parts, mat, (x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (0, 0, -1))


def add_cylinder_x(parts, mat, center, radius, half_width, segments=16):
    """Add a cylinder whose axis runs along X, used for the wheels."""
    import math

    cx, cy, cz = center
    x0, x1 = cx - half_width, cx + half_width
    for i in range(segments):
        a0 = 2 * math.pi * i / segments
        a1 = 2 * math.pi * (i + 1) / segments
        y0, z0 = cy + radius * math.cos(a0), cz + radius * math.sin(a0)
        y1, z1 = cy + radius * math.cos(a1), cz + radius * math.sin(a1)
        mid = (a0 + a1) / 2
        normal = (0.0, math.cos(mid), math.sin(mid))
        _quad(parts, mat, (x0, y0, z0), (x1, y0, z0), (x1, y1, z1), (x0, y1, z1), normal)
        # End caps, one triangle per segment.
        for x, sign in ((x0, -1.0), (x1, 1.0)):
            base = len(parts[mat]["positions"])
            parts[mat]["positions"].extend([(x, cy, cz), (x, y0, z0), (x, y1, z1)])
            parts[mat]["normals"].extend([(sign, 0, 0)] * 3)
            tri = [base, base + 1, base + 2]
            v0 = _sub(parts[mat]["positions"][tri[1]], parts[mat]["positions"][tri[0]])
            v1 = _sub(parts[mat]["positions"][tri[2]], parts[mat]["positions"][tri[0]])
            if _cross(v0, v1)[0] * sign < 0:
                tri = [base, base + 2, base + 1]
            parts[mat]["indices"].extend(tri)


def build_parts():
    parts = {
        name: {"positions": [], "normals": [], "indices": []}
        for name, *_rest in MATERIALS
    }

    # Main body and cabin.
    add_box(parts, "body", (0.0, 0.65, 0.0), (1.80, 0.50, 4.30))
    add_box(parts, "body", (0.0, 1.15, 0.35), (1.55, 0.50, 2.00))

    # Glass panes that stick out slightly from the cabin.
    add_box(parts, "glass", (0.0, 1.16, -0.66), (1.36, 0.34, 0.05))
    add_box(parts, "glass", (0.0, 1.16, 1.36), (1.36, 0.34, 0.05))
    for side in (-1.0, 1.0):
        add_box(parts, "glass", (side * 0.78, 1.16, 0.35), (0.05, 0.34, 1.62))

    # Bumpers, headlights and taillights.
    add_box(parts, "trim", (0.0, 0.48, -2.20), (1.76, 0.22, 0.16))
    add_box(parts, "trim", (0.0, 0.48, 2.20), (1.76, 0.22, 0.16))
    for side in (-1.0, 1.0):
        add_box(parts, "headlight", (side * 0.62, 0.72, -2.17), (0.32, 0.14, 0.08))
        add_box(parts, "taillight", (side * 0.62, 0.74, 2.17), (0.34, 0.12, 0.08))

    # Four wheels with rims on both sides.
    for side in (-1.0, 1.0):
        for z in (-1.38, 1.38):
            center = (side * 0.86, 0.36, z)
            add_cylinder_x(parts, "tire", center, 0.36, 0.13)
            add_cylinder_x(parts, "rim", center, 0.20, 0.14)

    return parts


def build_glb(parts) -> bytes:
    blob = bytearray()
    buffer_views = []
    accessors = []
    primitives = []

    def add_view(data: bytes, target: int) -> int:
        while len(blob) % 4:
            blob.append(0)
        offset = len(blob)
        blob.extend(data)
        buffer_views.append(
            {"buffer": 0, "byteOffset": offset, "byteLength": len(data), "target": target}
        )
        return len(buffer_views) - 1

    for name, _color, _metallic, _roughness in MATERIALS:
        part = parts[name]
        positions = part["positions"]
        if not positions:
            continue
        pos_data = b"".join(struct.pack("<3f", *p) for p in positions)
        nrm_data = b"".join(struct.pack("<3f", *n) for n in part["normals"])
        idx_data = b"".join(struct.pack("<H", i) for i in part["indices"])

        pos_view = add_view(pos_data, 34962)
        nrm_view = add_view(nrm_data, 34962)
        idx_view = add_view(idx_data, 34963)

        mins = [min(p[k] for p in positions) for k in range(3)]
        maxs = [max(p[k] for p in positions) for k in range(3)]

        pos_acc = len(accessors)
        accessors.append(
            {
                "bufferView": pos_view,
                "componentType": 5126,
                "count": len(positions),
                "type": "VEC3",
                "min": mins,
                "max": maxs,
            }
        )
        nrm_acc = len(accessors)
        accessors.append(
            {"bufferView": nrm_view, "componentType": 5126, "count": len(positions), "type": "VEC3"}
        )
        idx_acc = len(accessors)
        accessors.append(
            {
                "bufferView": idx_view,
                "componentType": 5123,
                "count": len(part["indices"]),
                "type": "SCALAR",
            }
        )
        primitives.append(
            {
                "attributes": {"POSITION": pos_acc, "NORMAL": nrm_acc},
                "indices": idx_acc,
                "material": MAT_INDEX[name],
            }
        )

    gltf = {
        "asset": {"version": "2.0", "generator": "tools/make_car_glb.py"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "TestCar"}],
        "meshes": [{"name": "TestCar", "primitives": primitives}],
        "materials": [
            {
                "name": name,
                "pbrMetallicRoughness": {
                    "baseColorFactor": list(color),
                    "metallicFactor": metallic,
                    "roughnessFactor": roughness,
                },
            }
            for name, color, metallic, roughness in MATERIALS
        ],
        "buffers": [{"byteLength": len(blob)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
    }

    gltf_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(gltf_bytes) % 4:
        gltf_bytes += b" "
    while len(blob) % 4:
        blob.append(0)

    total = 12 + 8 + len(gltf_bytes) + 8 + len(blob)
    out = bytearray()
    out.extend(struct.pack("<4sII", b"glTF", 2, total))
    out.extend(struct.pack("<II", len(gltf_bytes), 0x4E4F534A))  # JSON
    out.extend(gltf_bytes)
    out.extend(struct.pack("<II", len(blob), 0x004E4942))  # BIN
    out.extend(blob)
    return bytes(out)


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    out_path = root / "assets" / "models" / "car.glb"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    data = build_glb(build_parts())
    out_path.write_bytes(data)
    print(f"Wrote {out_path} ({len(data)} bytes)")


if __name__ == "__main__":
    main()
