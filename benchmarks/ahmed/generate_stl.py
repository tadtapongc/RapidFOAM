#!/usr/bin/env python3
"""Analytic, watertight ASCII STL generator for the Ahmed et al. (1984) body.

Generates the standard Ahmed bluff-body geometry in RapidFOAM's default
coordinate convention:
  - Flow axis:      -z  (front nose at z = +1.044 m, rear base at z = 0.0 m)
  - Up axis:        +y  (ground at y = 0.0 m, body bottom at y = 0.050 m)
  - Lateral axis:    x  (symmetry plane at x = 0.0 m, width W = 0.389 m)

Standard dimensions (Ahmed, Ramm & Faltin, 1984, SAE Paper 840300):
  - Length L = 1.044 m
  - Width  W = 0.389 m  (half-width 0.1945 m)
  - Height H = 0.288 m  (body top at y = 0.338 m)
  - Ground clearance G = 0.050 m
  - Front edge fillet radius R = 0.100 m
  - Rear slant length L_s = 0.222 m (measured along the inclined slant surface)
  - Four cylindrical stilts: diameter 0.030 m, height 0.050 m

Both ``ahmed_body.stl`` and ``ahmed_stilts.stl`` are emitted as strictly
watertight, closed, outward-oriented manifold ASCII STL meshes so they pass
``surfaceCheck`` cleanly and work for both symmetry half-model and full-model
simulations.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

# Make sure repo src/ is importable when run directly as a script
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "src"))

from rapidfoam.geometry.stl import Triangle, write_stl

# Exact Ahmed (1984) dimensions in metres
LENGTH = 1.044
WIDTH = 0.389
HEIGHT = 0.288
CLEARANCE = 0.050
NOSE_RADIUS = 0.100
SLANT_LENGTH = 0.222
STILT_DIAMETER = 0.030
# Stilts centred at x = +/-0.1635 m (31 mm inside side edges) and z = 0.200 / 0.844 m
STILT_X = 0.1635
STILT_Z = (0.200, 0.844)
# Small overlap into body bottom so snappyHexMesh intersects stilts cleanly without
# coplanar faces while keeping each STL individually watertight.
STILT_EMBED_TOP = 0.005

Vec3 = tuple[float, float, float]


def _normal(v1: Vec3, v2: Vec3, v3: Vec3) -> Vec3:
    ax, ay, az = v2[0] - v1[0], v2[1] - v1[1], v2[2] - v1[2]
    bx, by, bz = v3[0] - v1[0], v3[1] - v1[1], v3[2] - v1[2]
    nx = ay * bz - az * by
    ny = az * bx - ax * bz
    nz = ax * by - ay * bx
    mag = math.sqrt(nx * nx + ny * ny + nz * nz)
    if mag <= 0.0:
        return (0.0, 0.0, 0.0)
    return (nx / mag, ny / mag, nz / mag)


def _tri(v1: Vec3, v2: Vec3, v3: Vec3) -> Triangle:
    return (_normal(v1, v2, v3), v1, v2, v3)


def _quad(v1: Vec3, v2: Vec3, v3: Vec3, v4: Vec3) -> list[Triangle]:
    """Emit two CCW triangles for quad (v1, v2, v3, v4)."""
    return [_tri(v1, v2, v3), _tri(v1, v3, v4)]


def _rect_ring_points(
    hx: float,
    y_lo: float,
    y_hi: float,
    z: float,
    nx_seg: int,
    ny_seg: int,
) -> list[Vec3]:
    """Return a CCW (viewed from +z) loop of points around [-hx, hx] x [y_lo, y_hi].

    Order: bottom edge (-x -> +x), right edge (y_lo -> y_hi),
           top edge (+x -> -x), left edge (y_hi -> y_lo).
    """
    pts: list[Vec3] = []
    # Bottom edge: (-hx, y_lo) -> (+hx, y_lo)
    for i in range(nx_seg):
        u = i / nx_seg
        pts.append((-hx + 2.0 * hx * u, y_lo, z))
    # Right edge: (+hx, y_lo) -> (+hx, y_hi)
    for j in range(ny_seg):
        v = j / ny_seg
        pts.append((hx, y_lo + (y_hi - y_lo) * v, z))
    # Top edge: (+hx, y_hi) -> (-hx, y_hi)
    for i in range(nx_seg):
        u = i / nx_seg
        pts.append((hx - 2.0 * hx * u, y_hi, z))
    # Left edge: (-hx, y_hi) -> (-hx, y_lo)
    for j in range(ny_seg):
        v = j / ny_seg
        pts.append((-hx, y_hi - (y_hi - y_lo) * v, z))
    return pts


def _stitch_rings(ring_a: list[Vec3], ring_b: list[Vec3]) -> list[Triangle]:
    """Stitch two equal-length CCW loops with outward normals (ring_a -> ring_b)."""
    n = len(ring_a)
    assert len(ring_b) == n
    tris: list[Triangle] = []
    for i in range(n):
        j = (i + 1) % n
        # Viewed from outside, going from ring_a (larger z) to ring_b (smaller z)
        # gives outward normal with (ring_a[i], ring_b[i], ring_b[j], ring_a[j]).
        tris.extend(_quad(ring_a[i], ring_b[i], ring_b[j], ring_a[j]))
    return tris


def _cap_ring_grid(
    hx: float,
    y_lo: float,
    y_hi: float,
    z: float,
    nx_seg: int,
    ny_seg: int,
    outward_pos_z: bool,
) -> list[Triangle]:
    """Cap a rectangular ring with a structured ``nx_seg x ny_seg`` quad grid.

    Boundary vertices match :func:`_rect_ring_points` bit-for-bit so the mesh
    stays strictly watertight while avoiding acute fan triangles at corners.
    """
    xs = [-hx + 2.0 * hx * (i / nx_seg) for i in range(nx_seg + 1)]
    ys = [y_lo + (y_hi - y_lo) * (j / ny_seg) for j in range(ny_seg + 1)]
    tris: list[Triangle] = []
    for i in range(nx_seg):
        for j in range(ny_seg):
            p00: Vec3 = (xs[i], ys[j], z)
            p10: Vec3 = (xs[i + 1], ys[j], z)
            p11: Vec3 = (xs[i + 1], ys[j + 1], z)
            p01: Vec3 = (xs[i], ys[j + 1], z)
            if outward_pos_z:
                tris.extend(_quad(p00, p10, p11, p01))
            else:
                tris.extend(_quad(p00, p01, p11, p10))
    return tris


def build_ahmed_body_triangles(
    slant_deg: float,
    *,
    n_nose_rings: int = 16,
    nz_mid: int = 1,
    nz_slant: int = 1,
    nx_seg: int = 1,
    ny_seg: int = 1,
) -> list[Triangle]:
    """Return watertight outward-facing triangles for the main Ahmed body."""
    if not (0.0 <= slant_deg <= 60.0):
        raise ValueError(f"slant_deg must be in [0, 60], got {slant_deg}")

    hx_outer = WIDTH / 2.0
    y_bot = CLEARANCE
    y_top = CLEARANCE + HEIGHT
    z_nose_base = LENGTH - NOSE_RADIUS

    rad = math.radians(slant_deg)
    slant_run = SLANT_LENGTH * math.cos(rad)
    slant_drop = SLANT_LENGTH * math.sin(rad)
    y_rear_top = y_top - slant_drop
    if y_rear_top <= y_bot + 1e-4:
        raise ValueError("Slant angle drops below body bottom")

    hx_inner = hx_outer - NOSE_RADIUS
    y_inner_lo = y_bot + NOSE_RADIUS
    y_inner_hi = y_top - NOSE_RADIUS

    # Build ordered rings from front flat face (z = LENGTH) back to rear base (z = 0).
    rings: list[list[Vec3]] = []

    # 1. Rounded nose: concentric rectangular rings from theta=pi/2 (flat front)
    #    down to theta=0 (z = z_nose_base). Radius profile: d = R * cos(theta),
    #    z = z_nose_base + R * sin(theta).
    for k in range(n_nose_rings + 1):
        theta = (math.pi / 2.0) * (1.0 - k / n_nose_rings)
        d = NOSE_RADIUS * math.cos(theta)
        z = z_nose_base + NOSE_RADIUS * math.sin(theta)
        rings.append(_rect_ring_points(hx_inner + d, y_inner_lo - d, y_inner_hi + d, z, nx_seg, ny_seg))

    # 2. Constant cross-section middle body down to slant start (z = slant_run)
    for k in range(1, nz_mid + 1):
        z = z_nose_base + (slant_run - z_nose_base) * (k / nz_mid)
        rings.append(_rect_ring_points(hx_outer, y_bot, y_top, z, nx_seg, ny_seg))

    # 3. Rear slant down to rear base (z = 0.0)
    for k in range(1, nz_slant + 1):
        frac = k / nz_slant
        z = slant_run * (1.0 - frac)
        yt = y_top + (y_rear_top - y_top) * frac
        rings.append(_rect_ring_points(hx_outer, y_bot, yt, z, nx_seg, ny_seg))

    tris: list[Triangle] = []
    # Front flat cap (+z normal)
    tris.extend(
        _cap_ring_grid(hx_inner, y_inner_lo, y_inner_hi, LENGTH, nx_seg, ny_seg, outward_pos_z=True)
    )
    # Side skin rings from front to back
    for a, b in zip(rings, rings[1:]):
        tris.extend(_stitch_rings(a, b))
    # Rear vertical base cap (-z normal)
    tris.extend(
        _cap_ring_grid(hx_outer, y_bot, y_rear_top, 0.0, nx_seg, ny_seg, outward_pos_z=False)
    )
    return tris


def _cylinder_triangles(
    cx: float,
    cz: float,
    y_lo: float,
    y_hi: float,
    radius: float,
    n_seg: int = 24,
) -> list[Triangle]:
    """Return watertight outward-facing triangles for a vertical cylinder."""
    bot_ring: list[Vec3] = []
    top_ring: list[Vec3] = []
    for i in range(n_seg):
        ang = 2.0 * math.pi * i / n_seg
        x = cx + radius * math.cos(ang)
        z = cz + radius * math.sin(ang)
        bot_ring.append((x, y_lo, z))
        top_ring.append((x, y_hi, z))

    bot_c: Vec3 = (cx, y_lo, cz)
    top_c: Vec3 = (cx, y_hi, cz)
    tris: list[Triangle] = []
    for i in range(n_seg):
        j = (i + 1) % n_seg
        # Outward side normal points radially away from (cx, y, cz):
        # At ang=0 (+x), ang=dtheta (+x,+z): (bot[j]-bot[i]) ~ +z, (top[i]-bot[i]) ~ +y,
        # so (+y) x (+z) = +x (outward!). Thus (bot[i], top[i], top[j], bot[j]).
        tris.extend(_quad(bot_ring[i], top_ring[i], top_ring[j], bot_ring[j]))
        # Top cap (+y normal): (+z) x (+x) = +y -> (top_c, top[j], top[i])
        tris.append(_tri(top_c, top_ring[j], top_ring[i]))
        # Bottom cap (-y normal): (+x) x (+z) = -y -> (bot_c, bot[i], bot[j])
        tris.append(_tri(bot_c, bot_ring[i], bot_ring[j]))
    return tris


def build_ahmed_stilts_triangles(
    *,
    n_seg: int = 24,
    half_model: bool = False,
) -> list[Triangle]:
    """Return watertight triangles for the 4 (or 2 if half_model) cylindrical stilts."""
    radius = STILT_DIAMETER / 2.0
    x_positions = (STILT_X,) if half_model else (-STILT_X, STILT_X)
    tris: list[Triangle] = []
    for sx in x_positions:
        for sz in STILT_Z:
            tris.extend(
                _cylinder_triangles(
                    sx, sz, 0.0, CLEARANCE + STILT_EMBED_TOP, radius, n_seg=n_seg
                )
            )
    return tris


def generate_ahmed_stls(
    out_dir: str | Path,
    slant_deg: float,
    *,
    include_stilts: bool = True,
    half_stilts: bool = False,
) -> dict[str, Path]:
    """Generate watertight Ahmed body (+ optional stilts) ASCII STLs into ``out_dir``."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    body_path = out / "ahmed_body.stl"
    write_stl(body_path, "ahmed_body", build_ahmed_body_triangles(slant_deg))
    paths["ahmed_body"] = body_path

    if include_stilts:
        stilts_path = out / "ahmed_stilts.stl"
        write_stl(stilts_path, "ahmed_stilts", build_ahmed_stilts_triangles(half_model=half_stilts))
        paths["ahmed_stilts"] = stilts_path

    return paths


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate watertight Ahmed body ASCII STLs.")
    parser.add_argument("--slant", type=float, default=35.0, help="Rear slant angle in degrees (default: 35)")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for STL files")
    parser.add_argument("--no-stilts", action="store_true", help="Omit the cylindrical stilts STL")
    parser.add_argument("--half-stilts", action="store_true", help="Emit only +x stilts (for x=0 symmetry)")
    args = parser.parse_args()

    paths = generate_ahmed_stls(
        args.out_dir,
        args.slant,
        include_stilts=not args.no_stilts,
        half_stilts=args.half_stilts,
    )
    for stem, path in paths.items():
        print(f"  ✓ {stem}: {path}")


if __name__ == "__main__":
    main()
