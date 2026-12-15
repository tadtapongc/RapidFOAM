"""Fetch and convert the AutoCFD5 DrivAer notchback geometry for the benchmark.

The geometry is NOT stored in this repository (its licence is unclear; research use
only). This script downloads the workshop STL (or reads a copy you already have),
checks its SHA-256, and writes the car as three binary STL files next to this script
(``*.stl`` is git-ignored; pass ``--ascii`` for ASCII):

* ``drivaer_body.stl``    - body, underbody, mirrors, exhaust, powertrain, grilles
* ``drivaer_wheels.stl``  - tyres, rims, brake discs, wheel supports
* ``drivaer_plinths.stl`` - the tyre contact plinths that join the tyres to the floor

The workshop file also holds its own domain (``domain_*``) and post-processing
surfaces (``CTRL_SURFACE_*``); those are dropped, as are the non-standard ``color``
lines. Coordinates stay in metres, flow along +x, z up, floor at z = -0.3176 m.

Usage::

    python benchmarks/drivaer_notchback/prepare_geometry.py            # download
    python benchmarks/drivaer_notchback/prepare_geometry.py --source FILE.stl.gz

Standard library only, so it runs on the cluster's login node.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import struct
import sys
import urllib.request
from pathlib import Path

URL = (
    "https://autocfd5.s3.eu-west-1.amazonaws.com/test-cases/case2/"
    "DrivAer_Notchback_baseline_geometry.stl.gz"
)
SHA256 = "ef04c7964530f32a8c805efd8c26364f8e63ee508084292295ab0b15d828001f"
HERE = Path(__file__).resolve().parent

DROP_PREFIXES = ("domain_", "CTRL_SURFACE_")
WHEEL_PREFIXES = ("Tires_", "Rims_", "Brake_Disc_", "Wheel_Support_")
PLINTH_PREFIXES = ("Tire_Plinth_",)


def group_of(solid: str) -> str | None:
    """Output group of a workshop solid name, or ``None`` to drop it."""
    if solid.startswith(DROP_PREFIXES):
        return None
    if solid.startswith(PLINTH_PREFIXES):
        return "drivaer_plinths"
    if solid.startswith(WHEEL_PREFIXES):
        return "drivaer_wheels"
    return "drivaer_body"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


_BINARY_FACET = struct.Struct("<12f2x")


def _binary_header(name: str) -> bytes:
    """80-byte non-'solid' header (OpenFOAM v2606 misdetects 'solid...' binary STLs as ASCII)."""
    return f"RapidFOAM binary STL ({name})".encode("ascii", errors="replace")[:80].ljust(80, b" ")


def convert(lines, out_dir: Path, *, binary: bool = True) -> dict[str, dict]:
    """Split the workshop STL text into the grouped car files; return per-group stats.

    Writes binary STL by default (5x smaller, non-``solid`` header for OpenFOAM v2606); pass
    ``binary=False`` for ASCII (one solid per file, named after its file stem).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    handles: dict[str, object] = {}
    stats: dict[str, dict] = {}
    dropped: dict[str, int] = {}
    group: str | None = None
    solid = ""
    curr_normal = (0.0, 0.0, 0.0)
    curr_verts: list[tuple[float, float, float]] = []
    pack = _BINARY_FACET.pack
    try:
        for raw in lines:
            line = raw.strip()
            if not line or line.startswith("color"):
                continue
            if line.startswith("solid"):
                solid = line[5:].strip()
                group = group_of(solid)
                curr_verts = []
                if group is None:
                    dropped[solid] = 0
                elif group not in handles:
                    if binary:
                        fh = (out_dir / f"{group}.stl").open("wb")
                        fh.write(_binary_header(group))
                        fh.write(struct.pack("<I", 0))
                    else:
                        fh = (out_dir / f"{group}.stl").open("w", encoding="ascii", newline="\n")
                        fh.write(f"solid {group}\n")
                    handles[group] = fh
                    stats[group] = {"facets": 0, "solids": [], "min": [1e30] * 3, "max": [-1e30] * 3}
                if group is not None:
                    stats[group]["solids"].append(solid)
                continue
            if line.startswith("endsolid"):
                group = None
                curr_verts = []
                continue
            if group is None:
                if line.startswith("facet"):
                    dropped[solid] = dropped.get(solid, 0) + 1
                continue
            fh = handles[group]
            if line.startswith("facet"):
                stats[group]["facets"] += 1
                if binary:
                    parts = line.split()
                    if len(parts) >= 5 and parts[1] == "normal":
                        curr_normal = (float(parts[2]), float(parts[3]), float(parts[4]))
                    else:
                        curr_normal = (0.0, 0.0, 0.0)
                    curr_verts = []
                else:
                    fh.write(f"  {line}\n")
            elif line.startswith("vertex"):
                xyz = tuple(float(v) for v in line.split()[1:4])
                st = stats[group]
                st["min"] = [min(a, b) for a, b in zip(st["min"], xyz)]
                st["max"] = [max(a, b) for a, b in zip(st["max"], xyz)]
                if binary:
                    curr_verts.append(xyz)
                    if len(curr_verts) == 3:
                        fh.write(pack(*curr_normal, *curr_verts[0], *curr_verts[1], *curr_verts[2]))
                        curr_verts = []
                else:
                    fh.write(f"      {line}\n")
            elif not binary:
                if line.startswith(("outer", "endloop")):
                    fh.write(f"    {line}\n")
                else:
                    fh.write(f"  {line}\n")
    finally:
        for name, fh in handles.items():
            if binary:
                fh.seek(80)
                fh.write(struct.pack("<I", stats[name]["facets"]))
            else:
                fh.write(f"endsolid {name}\n")
            fh.close()
    stats["_dropped"] = dropped
    return stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--source", type=Path, help="existing .stl.gz (default: download it)")
    ap.add_argument("--out-dir", type=Path, default=HERE)
    ap.add_argument("--skip-checksum", action="store_true", help="accept a source whose SHA-256 differs")
    ap.add_argument("--ascii", action="store_true", help="write ASCII STL instead of binary")
    args = ap.parse_args(argv)

    source = args.source
    if source is None:
        source = args.out_dir / "DrivAer_Notchback_baseline_geometry.stl.gz"
        if not source.is_file():
            print(f"Downloading {URL} (~275 MB) ...")
            urllib.request.urlretrieve(URL, str(source))
    digest = sha256_of(source)
    if digest != SHA256 and not args.skip_checksum:
        print(f"SHA-256 mismatch for {source}: {digest} (expected {SHA256})", file=sys.stderr)
        return 1

    opener = gzip.open if source.suffix == ".gz" else open
    with opener(source, "rt", encoding="ascii", errors="replace") as fh:
        stats = convert(fh, args.out_dir, binary=not args.ascii)

    dropped = stats.pop("_dropped")
    lo = [min(s["min"][i] for s in stats.values()) for i in range(3)]
    hi = [max(s["max"][i] for s in stats.values()) for i in range(3)]
    for name, st in sorted(stats.items()):
        print(f"{name}: {st['facets']} facets from {len(st['solids'])} solids")
    print(f"dropped {len(dropped)} solids ({sum(dropped.values())} facets): {', '.join(sorted(dropped))}")
    print("car bbox min " + " ".join(f"{v:.4f}" for v in lo) + "  max " + " ".join(f"{v:.4f}" for v in hi))
    return 0


if __name__ == "__main__":
    sys.exit(main())
