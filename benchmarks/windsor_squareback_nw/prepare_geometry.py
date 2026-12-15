"""Convert the Loughborough Windsor body geometry for the benchmark.

The geometry is NOT stored in this repository: the dataset is licensed CC BY-NC 4.0
(Varney, Pavia, Passmore & Crickmore, Loughborough University,
doi:10.17028/rd.lboro.13161284). This script reads the dataset's binary STL of the
square-back model without wheels (``Windsor_Square_nW_Simplified_Assembly.stl``, in
millimetres), checks its SHA-256, and writes it as two binary STLs in metres next to
this script (``*.stl`` is git-ignored; pass ``--ascii`` for ASCII):

* ``windsor_nw_body.stl`` - the body (every shell of the assembly except the pins)
* ``windsor_nw_pins.stl`` - the four mounting pins, which carry the model to the
  balance under the floor, so they are part of the measured force

The assembly is a set of separate closed shells. A pin is a shell whose lowest point
is below the body's underside (the lowest point of the largest shell): the pins run
from inside the body through the floor. Keeping them in their own STL lets a mesh
refinement under the body (``mesh_params.ground_gap``) leave them out; the scored
force is the total of both patches, as before.

Coordinates keep the dataset's frame (SAE J1594): origin mid-track, mid-wheelbase on
the tunnel floor, x rearward (= flow direction), y to the right, z up.

Usage::

    python benchmarks/windsor_squareback_nw/prepare_geometry.py --source Geometry.zip
    python benchmarks/windsor_squareback_nw/prepare_geometry.py --source "Geometry/STL Files"

Standard library only, so it runs on the cluster's login node.
"""

from __future__ import annotations

import argparse
import hashlib
import struct
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE_NAME = "Windsor_Square_nW_Simplified_Assembly.stl"
SHA256 = "e8e9f92b6ce59478430c5179b14c3abc225ed8dc0c7124cf95a8dfa8d5389b81"
OUT_NAME = "windsor_nw"
BODY_NAME = "windsor_nw_body"
PINS_NAME = "windsor_nw_pins"
EXPECTED_PINS = 4
MM_TO_M = 0.001
WELD_DIGITS = 4  # vertices closer than 1e-4 mm are one vertex when finding shells


def read_source(source: Path) -> bytes:
    """Return the assembly STL bytes from a dataset zip, a folder or the file itself."""
    if source.is_dir():
        return (source / SOURCE_NAME).read_bytes()
    if source.suffix.lower() == ".zip":
        with zipfile.ZipFile(source) as zf:
            name = next(n for n in zf.namelist() if n.endswith("/" + SOURCE_NAME) or n == SOURCE_NAME)
            return zf.read(name)
    return source.read_bytes()


def binary_triangles(data: bytes):
    """Yield (normal, v1, v2, v3) tuples from a binary STL."""
    if len(data) < 84:
        raise ValueError("not a binary STL (shorter than its header)")
    count = struct.unpack_from("<I", data, 80)[0]
    if len(data) != 84 + 50 * count:
        raise ValueError(f"not a binary STL ({len(data)} bytes for {count} facets)")
    for i in range(count):
        v = struct.unpack_from("<12f", data, 84 + 50 * i)
        yield v[0:3], v[3:6], v[6:9], v[9:12]


def shells(triangles: list) -> list[list[int]]:
    """Group triangle indices into connected shells (triangles sharing a vertex)."""
    parent: list[int] = []
    index: dict[tuple, int] = {}

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first_vertex: list[int] = []
    for tri in triangles:
        ids = []
        for vert in tri[1:]:
            key = tuple(round(c, WELD_DIGITS) for c in vert)
            if key not in index:
                index[key] = len(parent)
                parent.append(len(parent))
            ids.append(index[key])
        root = find(ids[0])
        for other in ids[1:]:
            other = find(other)
            if other != root:
                parent[other] = root
        first_vertex.append(ids[0])
    groups: dict[int, list[int]] = {}
    for t, v in enumerate(first_vertex):
        groups.setdefault(find(v), []).append(t)
    return sorted(groups.values(), key=len, reverse=True)


def split_pins(triangles: list, up: int = 2) -> tuple[list, list]:
    """``(body, pins)`` triangles: pins are shells reaching below the largest shell's lowest point."""
    groups = shells(triangles)
    if not groups:
        return [], []

    def lowest(group: list[int]) -> float:
        return min(v[up] for t in group for v in triangles[t][1:])

    body_floor = lowest(groups[0])
    body, pins = [], []
    for group in groups:
        target = pins if lowest(group) < body_floor - 1e-6 else body
        target.extend(triangles[t] for t in group)
    return body, pins


_BINARY_FACET = struct.Struct("<12f2x")


def _binary_header(name: str) -> bytes:
    """80-byte non-'solid' header (OpenFOAM v2606 misdetects 'solid...' binary STLs as ASCII)."""
    return f"RapidFOAM binary STL ({name})".encode("ascii", errors="replace")[:80].ljust(80, b" ")


def write_binary(triangles: list, out_path: Path, name: str, scale: float = MM_TO_M) -> dict:
    """Write *triangles* (normal, v1, v2, v3) as a binary STL scaled by *scale*; return facet count and bbox."""
    lo, hi = [1e30] * 3, [-1e30] * 3
    pack = _BINARY_FACET.pack
    with out_path.open("wb") as fh:
        fh.write(_binary_header(name))
        fh.write(struct.pack("<I", len(triangles)))
        for normal, v1, v2, v3 in triangles:
            s1 = (v1[0] * scale, v1[1] * scale, v1[2] * scale)
            s2 = (v2[0] * scale, v2[1] * scale, v2[2] * scale)
            s3 = (v3[0] * scale, v3[1] * scale, v3[2] * scale)
            for xyz in (s1, s2, s3):
                lo = [min(a, b) for a, b in zip(lo, xyz)]
                hi = [max(a, b) for a, b in zip(hi, xyz)]
            fh.write(pack(*normal, *s1, *s2, *s3))
    return {"facets": len(triangles), "min": lo, "max": hi}


def write_ascii(triangles: list, out_path: Path, name: str, scale: float = MM_TO_M) -> dict:
    """Write *triangles* (normal, v1, v2, v3) as an ASCII STL scaled by *scale*; return facet count and bbox."""
    lo, hi = [1e30] * 3, [-1e30] * 3
    with out_path.open("w", encoding="ascii", newline="\n") as fh:
        fh.write(f"solid {name}\n")
        for normal, *verts in triangles:
            fh.write("  facet normal {:.6e} {:.6e} {:.6e}\n    outer loop\n".format(*normal))
            for vert in verts:
                xyz = [c * scale for c in vert]
                lo = [min(a, b) for a, b in zip(lo, xyz)]
                hi = [max(a, b) for a, b in zip(hi, xyz)]
                fh.write("      vertex {:.9e} {:.9e} {:.9e}\n".format(*xyz))
            fh.write("    endloop\n  endfacet\n")
        fh.write(f"endsolid {name}\n")
    return {"facets": len(triangles), "min": lo, "max": hi}


def convert_split(
    data: bytes,
    out_dir: Path,
    expected_pins: int | None = EXPECTED_PINS,
    *,
    binary: bool = True,
) -> dict:
    """Write the body and the pins of *data* (binary STL, mm) as two STLs in metres (binary by default)."""
    triangles = list(binary_triangles(data))
    body, pins = split_pins(triangles)
    n_pins = sum(1 for _ in shells(pins)) if pins else 0
    if expected_pins is not None and n_pins != expected_pins:
        raise ValueError(f"found {n_pins} pin shells, expected {expected_pins}")
    writer = write_binary if binary else write_ascii
    return {
        BODY_NAME: writer(body, out_dir / f"{BODY_NAME}.stl", BODY_NAME),
        PINS_NAME: writer(pins, out_dir / f"{PINS_NAME}.stl", PINS_NAME),
        "pin_shells": n_pins,
    }


def convert(
    data: bytes,
    out_path: Path,
    name: str = OUT_NAME,
    scale: float = MM_TO_M,
    *,
    binary: bool = True,
) -> dict:
    """Write *data* (binary STL) as an STL scaled by *scale* (binary by default); return facet count and bbox."""
    if binary:
        return write_binary(list(binary_triangles(data)), out_path, name, scale=scale)
    lo, hi, facets = [1e30] * 3, [-1e30] * 3, 0
    with out_path.open("w", encoding="ascii", newline="\n") as fh:
        fh.write(f"solid {name}\n")
        for normal, *verts in binary_triangles(data):
            facets += 1
            fh.write("  facet normal {:.6e} {:.6e} {:.6e}\n    outer loop\n".format(*normal))
            for vert in verts:
                xyz = [c * scale for c in vert]
                lo = [min(a, b) for a, b in zip(lo, xyz)]
                hi = [max(a, b) for a, b in zip(hi, xyz)]
                fh.write("      vertex {:.9e} {:.9e} {:.9e}\n".format(*xyz))
            fh.write("    endloop\n  endfacet\n")
        fh.write(f"endsolid {name}\n")
    return {"facets": facets, "min": lo, "max": hi}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--source", type=Path, required=True,
                    help="the dataset's Geometry.zip, its 'STL Files' folder, or the assembly STL")
    ap.add_argument("--out-dir", type=Path, default=HERE)
    ap.add_argument("--skip-checksum", action="store_true", help="accept a source whose SHA-256 differs")
    ap.add_argument("--ascii", action="store_true", help="write ASCII STL instead of binary")
    args = ap.parse_args(argv)

    data = read_source(args.source)
    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256 and not args.skip_checksum:
        print(f"SHA-256 mismatch for {SOURCE_NAME}: {digest} (expected {SHA256})", file=sys.stderr)
        return 1
    try:
        stats = convert_split(data, args.out_dir, binary=not args.ascii)
    except ValueError as exc:
        print(f"{SOURCE_NAME}: {exc}", file=sys.stderr)
        return 1
    for name in (BODY_NAME, PINS_NAME):
        part = stats[name]
        print(f"{name}: {part['facets']} facets, bbox min "
              + " ".join(f"{v:.4f}" for v in part["min"])
              + "  max " + " ".join(f"{v:.4f}" for v in part["max"]))
    print(f"pin shells: {stats['pin_shells']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
