"""Convert the Loughborough Windsor body geometry, with wheels, for the benchmark.

The geometry is NOT stored in this repository: the dataset is licensed CC BY-NC 4.0
(Varney, Pavia, Passmore & Crickmore, Loughborough University,
doi:10.17028/rd.lboro.13161284). This script reads the dataset's binary STL of the
square-back model with wheels (``Windsor_Square_wW_Simplified_Assembly.stl``, in
millimetres), checks its SHA-256, splits it and writes binary STLs in metres next to
this script (``*.stl`` is git-ignored; pass ``--ascii`` for ASCII):

* ``windsor_ww_body.stl`` - the body, its four mounting pins and the axles outside the
  wheels
* ``windsor_ww_wheel_front.stl`` / ``windsor_ww_wheel_rear.stl`` - the two wheels on the
  +y side (the benchmark is a half model with its symmetry plane at y = 0; the -y
  wheels are dropped, the body is kept whole and clipped by the domain as in
  ``windsor_squareback_nw``)

A triangle belongs to a wheel when its centroid lies within the wheel's width
(|y| 139.5-194.5 mm) and within 75.5 mm of the wheel axis (x = -/+318.75 mm,
z = 75 mm), read from the dataset's separate ``Windsor_Wheels.stl``; the short axle
pieces inside the wheels go with the wheel.

Coordinates keep the dataset's frame (SAE J1594): origin mid-track, mid-wheelbase on
the tunnel floor, x rearward (= flow direction), y to the right, z up.

Usage::

    python benchmarks/windsor_squareback_ww/prepare_geometry.py --source Geometry.zip
    python benchmarks/windsor_squareback_ww/prepare_geometry.py --source "Geometry/STL Files"

Standard library only, so it runs on the cluster's login node.
"""

from __future__ import annotations

import argparse
import hashlib
import math
import struct
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from benchmarks.windsor_squareback_nw.prepare_geometry import (  # noqa: E402
    _BINARY_FACET,
    _binary_header,
    binary_triangles,
)

SOURCE_NAME = "Windsor_Square_wW_Simplified_Assembly.stl"
SHA256 = "c6467053f83ba5a0a4d9c6c6d2c655f491c71073e8843dbaffdf0cd18b0fa54e"
MM_TO_M = 0.001
BODY = "windsor_ww_body"
WHEELS = {"front": "windsor_ww_wheel_front", "rear": "windsor_ww_wheel_rear"}
WHEEL_X_MM = 318.75  # axle position, front at -x (x is rearward)
WHEEL_Z_MM = 75.0
WHEEL_R_MM = 75.5  # 75 mm tyre radius plus 0.5 mm
WHEEL_Y_MM = (139.0, 195.0)  # 139.5-194.5 mm plus 0.5 mm


def read_source(source: Path) -> bytes:
    """Return the assembly STL bytes from a dataset zip, a folder or the file itself."""
    if source.is_dir():
        return (source / SOURCE_NAME).read_bytes()
    if source.suffix.lower() == ".zip":
        with zipfile.ZipFile(source) as zf:
            name = next(n for n in zf.namelist() if n.endswith("/" + SOURCE_NAME) or n == SOURCE_NAME)
            return zf.read(name)
    return source.read_bytes()


def part_of(verts) -> str | None:
    """``BODY``, a ``WHEELS`` name (+y side), or ``None`` for a -y wheel triangle (mm)."""
    cx, cy, cz = (sum(v[i] for v in verts) / 3.0 for i in range(3))
    if WHEEL_Y_MM[0] <= abs(cy) <= WHEEL_Y_MM[1] and math.hypot(abs(cx) - WHEEL_X_MM, cz - WHEEL_Z_MM) <= WHEEL_R_MM:
        if cy < 0:
            return None
        return WHEELS["front" if cx < 0 else "rear"]
    return BODY


def split(data: bytes, out_dir: Path, scale: float = MM_TO_M, *, binary: bool = True) -> dict[str, dict]:
    """Write the body and +y wheels of *data* (binary STL, mm) as STLs in metres (binary by default)."""
    names = [BODY, *WHEELS.values()]
    stats = {n: {"facets": 0, "min": [1e30] * 3, "max": [-1e30] * 3} for n in names}
    if binary:
        handles = {n: (out_dir / f"{n}.stl").open("wb") for n in names}
    else:
        handles = {n: (out_dir / f"{n}.stl").open("w", encoding="ascii", newline="\n") for n in names}
    pack = _BINARY_FACET.pack
    try:
        for n, fh in handles.items():
            if binary:
                fh.write(_binary_header(n))
                fh.write(struct.pack("<I", 0))
            else:
                fh.write(f"solid {n}\n")
        for normal, v1, v2, v3 in binary_triangles(data):
            verts = (v1, v2, v3)
            name = part_of(verts)
            if name is None:
                continue
            st, fh = stats[name], handles[name]
            st["facets"] += 1
            scaled = tuple((v[0] * scale, v[1] * scale, v[2] * scale) for v in verts)
            for xyz in scaled:
                st["min"] = [min(a, b) for a, b in zip(st["min"], xyz)]
                st["max"] = [max(a, b) for a, b in zip(st["max"], xyz)]
            if binary:
                fh.write(pack(*normal, *scaled[0], *scaled[1], *scaled[2]))
            else:
                fh.write("  facet normal {:.6e} {:.6e} {:.6e}\n    outer loop\n".format(*normal))
                for xyz in scaled:
                    fh.write("      vertex {:.9e} {:.9e} {:.9e}\n".format(*xyz))
                fh.write("    endloop\n  endfacet\n")
        for n, fh in handles.items():
            if binary:
                fh.seek(80)
                fh.write(struct.pack("<I", stats[n]["facets"]))
            else:
                fh.write(f"endsolid {n}\n")
    finally:
        for fh in handles.values():
            fh.close()
    return stats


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
    for name, st in split(data, args.out_dir, binary=not args.ascii).items():
        print(f"{name}: {st['facets']} facets  bbox min "
              + " ".join(f"{v:.4f}" for v in st["min"]) + "  max " + " ".join(f"{v:.4f}" for v in st["max"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
