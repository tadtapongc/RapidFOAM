"""Convert OpenFOAM's tutorial ``motorBike`` geometry into the benchmark's STL files.

The geometry ships with every OpenFOAM installation
(``$FOAM_TUTORIALS/resources/geometry/motorBike.obj.gz``, distributed with OpenFOAM under
GPL-3.0), so it is not stored here. It is the study's published cost reference
(``benchmarks/sensitivity/notes/mesh_setting_from_zero.md`` §4): anyone with OpenFOAM can rebuild
it. This script checks the file's SHA-256 (the OpenFOAM v2606 copy) and writes three binary
STL files next to itself (``*.stl`` is git-ignored; pass ``--ascii`` for ASCII):

* ``motorbike_body.stl``   - frame, fairings, engine, exhaust, seats, suspension, lights
* ``motorbike_wheels.stl`` - tyres, rims, brake discs and the rear chain hub
* ``motorbike_rider.stl``  - helmet, visor, body, gloves, boots

Every triangle is kept, including the ``*-shadow`` groups: they are reversed copies of the
thin parts (fairing, windshield, mud guards), the back faces of zero-thickness sheets, and
the OpenFOAM tutorial meshes them as they are. Coordinates stay as in the tutorial: metres,
flow along +x, z up, the tyres touching the ground at z = 0.

Usage::

    python benchmarks/motorbike/prepare_geometry.py                      # $FOAM_TUTORIALS
    python benchmarks/motorbike/prepare_geometry.py --source motorBike.obj.gz

Standard library only, so it runs on the cluster's login node.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import os
import struct
import sys
from pathlib import Path

SHA256 = "3e4033d06f84b2ab845c7caf6f7f9ab4da30fa61dc1447512b3a2f103a08388f"  # OpenFOAM v2606
HERE = Path(__file__).resolve().parent
GROUPS = ("motorbike_body", "motorbike_wheels", "motorbike_rider")

WHEEL_PREFIXES = ("fr-wh-", "rr-wh-")
RIDER_PREFIXES = ("rider-",)


def group_of(obj_group: str) -> str:
    """Output file for an OBJ group name such as ``fr-wh-tyre%37`` or ``frame:016-shadow%13``."""
    name = obj_group.strip()
    if name.startswith(WHEEL_PREFIXES):
        return "motorbike_wheels"
    if name.startswith(RIDER_PREFIXES):
        return "motorbike_rider"
    return "motorbike_body"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _binary_header(name: str) -> bytes:
    """80-byte non-'solid' header (OpenFOAM v2606 misdetects 'solid...' binary STLs as ASCII)."""
    return f"RapidFOAM binary STL ({name})".encode("ascii", errors="replace")[:80].ljust(80, b" ")


def _normal(a, b, c) -> tuple[float, float, float]:
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    mag = (nx * nx + ny * ny + nz * nz) ** 0.5
    return (nx / mag, ny / mag, nz / mag) if mag > 0.0 else (0.0, 0.0, 0.0)


def convert(lines, out_dir: Path, *, binary: bool = True) -> dict[str, dict]:
    """Write the OBJ text as the grouped motorbike STL files; return per-file stats.

    Polygons with more than three vertices are fanned into triangles (the v2606 file has
    none). Vertex indices may be negative (relative), as the OBJ format allows.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    verts: list[tuple[float, float, float]] = []
    tris: dict[str, list] = {g: [] for g in GROUPS}
    members: dict[str, list[str]] = {g: [] for g in GROUPS}
    group = "motorbike_body"
    for raw in lines:
        parts = raw.split()
        if not parts:
            continue
        tag = parts[0]
        if tag == "v":
            verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
        elif tag in ("g", "o"):
            label = raw.strip()[1:].strip()
            group = group_of(label)
            members[group].append(label)
        elif tag == "f":
            idx = []
            for token in parts[1:]:
                i = int(token.split("/")[0])
                idx.append(i - 1 if i > 0 else len(verts) + i)
            for k in range(1, len(idx) - 1):
                tris[group].append((verts[idx[0]], verts[idx[k]], verts[idx[k + 1]]))
    stats: dict[str, dict] = {}
    for name in GROUPS:
        faces = tris[name]
        if not faces:
            continue
        lo = [min(p[i] for f in faces for p in f) for i in range(3)]
        hi = [max(p[i] for f in faces for p in f) for i in range(3)]
        path = out_dir / f"{name}.stl"
        if binary:
            with path.open("wb") as fh:
                fh.write(_binary_header(name))
                fh.write(struct.pack("<I", len(faces)))
                pack = struct.Struct("<12f2x").pack
                for a, b, c in faces:
                    fh.write(pack(*_normal(a, b, c), *a, *b, *c))
        else:
            with path.open("w", encoding="ascii", newline="\n") as fh:
                fh.write(f"solid {name}\n")
                for a, b, c in faces:
                    n = _normal(a, b, c)
                    fh.write(f"  facet normal {n[0]:.6e} {n[1]:.6e} {n[2]:.6e}\n    outer loop\n")
                    for p in (a, b, c):
                        fh.write(f"      vertex {p[0]:.6e} {p[1]:.6e} {p[2]:.6e}\n")
                    fh.write("    endloop\n  endfacet\n")
                fh.write(f"endsolid {name}\n")
        stats[name] = {"facets": len(faces), "groups": members[name], "min": lo, "max": hi}
    return stats


def default_source() -> Path | None:
    tutorials = os.environ.get("FOAM_TUTORIALS")
    if not tutorials:
        return None
    return Path(tutorials) / "resources" / "geometry" / "motorBike.obj.gz"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--source", type=Path, help="motorBike.obj.gz (default: $FOAM_TUTORIALS/resources/geometry)")
    ap.add_argument("--out-dir", type=Path, default=HERE)
    ap.add_argument("--skip-checksum", action="store_true", help="accept a source whose SHA-256 differs")
    ap.add_argument("--ascii", action="store_true", help="write ASCII STL instead of binary")
    args = ap.parse_args(argv)

    source = args.source or default_source()
    if source is None or not source.is_file():
        print("motorBike.obj.gz not found: pass --source, or load OpenFOAM so $FOAM_TUTORIALS is set",
              file=sys.stderr)
        return 1
    digest = sha256_of(source)
    if digest != SHA256 and not args.skip_checksum:
        print(f"SHA-256 mismatch for {source}: {digest} (expected {SHA256}, OpenFOAM v2606)", file=sys.stderr)
        return 1

    opener = gzip.open if source.suffix == ".gz" else open
    with opener(source, "rt", encoding="ascii", errors="replace") as fh:
        stats = convert(fh, args.out_dir, binary=not args.ascii)

    for name, st in stats.items():
        print(f"{name}: {st['facets']} facets from {len(st['groups'])} OBJ groups")
    lo = [min(s["min"][i] for s in stats.values()) for i in range(3)]
    hi = [max(s["max"][i] for s in stats.values()) for i in range(3)]
    print("bike bbox min " + " ".join(f"{v:.4f}" for v in lo) + "  max " + " ".join(f"{v:.4f}" for v in hi))
    return 0


if __name__ == "__main__":
    sys.exit(main())
