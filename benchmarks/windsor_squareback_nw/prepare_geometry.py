"""Convert the Loughborough Windsor body geometry for the benchmark.

The geometry is NOT stored in this repository: the dataset is licensed CC BY-NC 4.0
(Varney, Pavia, Passmore & Crickmore, Loughborough University,
doi:10.17028/rd.lboro.13161284). This script reads the dataset's binary STL of the
square-back model without wheels (``Windsor_Square_nW_Simplified_Assembly.stl``, in
millimetres), checks its SHA-256, and writes it as one ASCII STL in metres next to
this script (``*.stl`` is git-ignored):

* ``windsor_nw.stl`` - the body and its four mounting pins (the pins carry the
  model to the balance under the floor, so they are part of the measured force)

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
MM_TO_M = 0.001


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


def convert(data: bytes, out_path: Path, name: str = OUT_NAME, scale: float = MM_TO_M) -> dict:
    """Write *data* (binary STL) as an ASCII STL scaled by *scale*; return facet count and bbox."""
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
    args = ap.parse_args(argv)

    data = read_source(args.source)
    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256 and not args.skip_checksum:
        print(f"SHA-256 mismatch for {SOURCE_NAME}: {digest} (expected {SHA256})", file=sys.stderr)
        return 1
    stats = convert(data, args.out_dir / f"{OUT_NAME}.stl")
    print(f"{OUT_NAME}: {stats['facets']} facets")
    print("bbox min " + " ".join(f"{v:.4f}" for v in stats["min"])
          + "  max " + " ".join(f"{v:.4f}" for v in stats["max"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
