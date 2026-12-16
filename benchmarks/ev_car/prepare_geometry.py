"""Write the team's EV car into the benchmark folder from a private copy of its STL.

The EV car is the study's binding budget case (``benchmarks/sensitivity/notes/preset_from_zero.md``
§4). Its geometry is the team's and is **never published** (not in git, not on Zenodo); the
study publishes only the frozen file's SHA-256 and the numbers measured on it. This script
reads a copy you already have (``--source``), refuses any file whose SHA-256 is not the frozen
version's, and writes ``ev_car.stl`` next to itself as binary STL with a non-``solid`` header
(``*.stl`` is git-ignored; pass ``--ascii`` for ASCII). Coordinates stay as exported: metres,
full car, flow along -z, up +y, ground at y = 0, mirror plane x = 0 (the case runs a half car).

Usage::

    python benchmarks/ev_car/prepare_geometry.py --source stl/EV_assem_openfoam.STL

Standard library only, so it runs on the cluster's login node.
"""

from __future__ import annotations

import argparse
import hashlib
import struct
import sys
from pathlib import Path

# Frozen 2026-12-16 (user): EV_assem_openfoam.STL, ASCII, 111,902 facets, 30,781,206 bytes.
SHA256 = "f2b1e28561b21689a8b0dbfe0e0357b29df48147aa70e79565b0b8d13087b2d5"
HERE = Path(__file__).resolve().parent
NAME = "ev_car"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _binary_header(name: str) -> bytes:
    """80-byte non-'solid' header (OpenFOAM v2606 misdetects 'solid...' binary STLs as ASCII)."""
    return f"RapidFOAM binary STL ({name})".encode("ascii", errors="replace")[:80].ljust(80, b" ")


def read_ascii_facets(lines) -> list[tuple[tuple[float, ...], ...]]:
    """``[(normal, v1, v2, v3), ...]`` from ASCII STL text; every solid in it is merged."""
    facets = []
    normal: tuple[float, ...] = (0.0, 0.0, 0.0)
    verts: list[tuple[float, ...]] = []
    for raw in lines:
        parts = raw.split()
        if not parts:
            continue
        if parts[0] == "facet":
            normal = tuple(float(v) for v in parts[2:5]) if len(parts) >= 5 else (0.0, 0.0, 0.0)
            verts = []
        elif parts[0] == "vertex":
            verts.append(tuple(float(v) for v in parts[1:4]))
            if len(verts) == 3:
                facets.append((normal, verts[0], verts[1], verts[2]))
    return facets


def is_binary_stl(path: Path) -> bool:
    size = path.stat().st_size
    with path.open("rb") as fh:
        head = fh.read(84)
    if len(head) < 84:
        return False
    return 84 + 50 * struct.unpack("<I", head[80:84])[0] == size


def read_facets(path: Path) -> list[tuple[tuple[float, ...], ...]]:
    if is_binary_stl(path):
        with path.open("rb") as fh:
            fh.seek(80)
            (count,) = struct.unpack("<I", fh.read(4))
            unpack = struct.Struct("<12f2x").unpack
            out = []
            for _ in range(count):
                v = unpack(fh.read(50))
                out.append((v[0:3], v[3:6], v[6:9], v[9:12]))
            return out
    with path.open("r", encoding="ascii", errors="replace") as fh:
        return read_ascii_facets(fh)


def write_stl(facets, path: Path, *, binary: bool = True) -> None:
    if binary:
        with path.open("wb") as fh:
            fh.write(_binary_header(path.stem))
            fh.write(struct.pack("<I", len(facets)))
            pack = struct.Struct("<12f2x").pack
            for n, a, b, c in facets:
                fh.write(pack(*n, *a, *b, *c))
        return
    with path.open("w", encoding="ascii", newline="\n") as fh:
        fh.write(f"solid {path.stem}\n")
        for n, a, b, c in facets:
            fh.write(f"  facet normal {n[0]:.6e} {n[1]:.6e} {n[2]:.6e}\n    outer loop\n")
            for p in (a, b, c):
                fh.write(f"      vertex {p[0]:.6e} {p[1]:.6e} {p[2]:.6e}\n")
            fh.write("    endloop\n  endfacet\n")
        fh.write(f"endsolid {path.stem}\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--source", type=Path, required=True, help="the team's EV_assem_openfoam.STL")
    ap.add_argument("--out-dir", type=Path, default=HERE)
    ap.add_argument("--skip-checksum", action="store_true",
                    help="accept a source whose SHA-256 differs (not the frozen budget geometry)")
    ap.add_argument("--ascii", action="store_true", help="write ASCII STL instead of binary")
    args = ap.parse_args(argv)

    if not args.source.is_file():
        print(f"{args.source} not found", file=sys.stderr)
        return 1
    digest = sha256_of(args.source)
    if digest != SHA256 and not args.skip_checksum:
        print(f"SHA-256 mismatch for {args.source}: {digest} (expected the frozen {SHA256})", file=sys.stderr)
        return 1
    facets = read_facets(args.source)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    write_stl(facets, args.out_dir / f"{NAME}.stl", binary=not args.ascii)
    pts = [p for f in facets for p in f[1:]]
    lo = [min(p[i] for p in pts) for i in range(3)]
    hi = [max(p[i] for p in pts) for i in range(3)]
    print(f"{NAME}: {len(facets)} facets")
    print("car bbox min " + " ".join(f"{v:.4f}" for v in lo) + "  max " + " ".join(f"{v:.4f}" for v in hi))
    return 0


if __name__ == "__main__":
    sys.exit(main())
