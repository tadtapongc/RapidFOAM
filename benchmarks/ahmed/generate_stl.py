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
  - Four cylindrical stilts: diameter 0.030 m, height 0.050 m, 0.202 m and 0.672 m
    behind the nose, 0.1635 m either side of the centreline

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
# Stilts centred at x = +/-0.1635 m (31 mm inside side edges), 202 mm and 672 mm behind the
# nose (Ahmed et al. 1984 Fig. 1; Meile et al. 2011 Fig. 1: 202 / 470 / 372 mm), i.e.
# z = 1.044 - 0.202 = 0.842 m and z = 0.372 m from the rear base.
STILT_X = 0.1635
STILT_Z = (0.372, 0.842)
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


def _rounded_rect_ring(
    hx: float,
    y_lo: float,
    y_hi: float,
    z: float,
    corner_r: float,
    n_corner: int = 5,
) -> list[Vec3]:
    """Return a CCW (viewed from +z) rounded-rectangle loop in ``[-hx, hx] x [y_lo, y_hi]``.

    Using a single straight segment between adjacent corner arcs avoids
    collinear vertices on flat faces while producing smooth spherical-like nose
    corners that prevent artificial corner separation.
    """
    r = max(1e-4, min(corner_r, hx - 1e-4, 0.5 * (y_hi - y_lo) - 1e-4))
    # Corner arc centres in CCW order: bottom-right, top-right, top-left, bottom-left
    corners = (
        (hx - r, y_lo + r, -0.5 * math.pi, 0.0),
        (hx - r, y_hi - r, 0.0, 0.5 * math.pi),
        (-hx + r, y_hi - r, 0.5 * math.pi, math.pi),
        (-hx + r, y_lo + r, math.pi, 1.5 * math.pi),
    )
    pts: list[Vec3] = []
    for cx, cy, a0, a1 in corners:
        for k in range(n_corner + 1):
            ang = a0 + (a1 - a0) * (k / n_corner)
            pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang), z))
    return pts


def _rect4(hx: float, y_lo: float, y_hi: float, z: float) -> list[Vec3]:
    """Return the 4 CCW (viewed from +z) corner points: BR, TR, TL, BL."""
    return [
        (hx, y_lo, z),
        (hx, y_hi, z),
        (-hx, y_hi, z),
        (-hx, y_lo, z),
    ]


def _stitch_rect_to_rounded(
    rect4: list[Vec3],
    rounded: list[Vec3],
    n_corner: int,
    *,
    rect_is_front: bool,
) -> list[Triangle]:
    """Watertightly stitch a 4-corner rectangle (BR, TR, TL, BL) to a rounded ring.

    Each corner arc of ``rounded`` has ``m = n_corner + 1`` points in the same
    BR, TR, TL, BL CCW order.  If ``rect_is_front`` is True, ``rect4`` is at
    larger ``z`` than ``rounded``; otherwise ``rounded`` is at larger ``z``.
    """
    m = n_corner + 1
    assert len(rect4) == 4 and len(rounded) == 4 * m
    tris: list[Triangle] = []

    def _emit_tri(a: Vec3, b: Vec3, c: Vec3) -> None:
        tris.append(_tri(a, b, c) if rect_is_front else _tri(a, c, b))

    def _emit_quad(a: Vec3, b: Vec3, c: Vec3, d: Vec3) -> None:
        tris.extend(_quad(a, b, c, d) if rect_is_front else _quad(a, d, c, b))

    for corner_idx in range(4):
        c_pt = rect4[corner_idx]
        next_pt = rect4[(corner_idx + 1) % 4]
        arc_start = corner_idx * m
        # Fan from rect corner to the corner's rounded arc
        for k in range(n_corner):
            p0 = rounded[arc_start + k]
            p1 = rounded[arc_start + k + 1]
            # Outward (front=rect -> back=rounded): (c_pt, p0, p1)
            _emit_tri(c_pt, p0, p1)
        # Flat face quad between end of this corner arc and start of next corner arc
        arc_end_pt = rounded[arc_start + n_corner]
        next_arc_start_pt = rounded[((corner_idx + 1) % 4) * m]
        # Outward (front=rect -> back=rounded): (c_pt, arc_end_pt, next_arc_start_pt, next_pt)
        _emit_quad(c_pt, arc_end_pt, next_arc_start_pt, next_pt)

    return tris


def _cap_rect4(rect4: list[Vec3], outward_pos_z: bool) -> list[Triangle]:
    """Cap a 4-corner CCW rectangle (BR, TR, TL, BL) with two triangles."""
    br, tr, tl, bl = rect4
    if outward_pos_z:
        return _quad(br, tr, tl, bl)
    return _quad(br, bl, tl, tr)


def build_ahmed_body_triangles(
    slant_deg: float,
    *,
    n_nose_rings: int = 12,
    n_corner: int = 4,
) -> list[Triangle]:
    """Return watertight outward-facing triangles for the main Ahmed body.

    The four front edges have the exact Ahmed (1984) 100 mm fillet radius with
    smoothly rounded front corners that blend cleanly into the crisp rectangular
    middle body and rear slant, avoiding both sharp nose-corner creases and
    high-aspect-ratio sliver triangles on the straight body.
    """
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

    # 1. Front flat face (z = LENGTH) and smooth interior rounded nose rings
    front_rect = _rect4(hx_inner, y_inner_lo, y_inner_hi, LENGTH)
    nose_rings: list[list[Vec3]] = []
    for k in range(1, n_nose_rings):
        theta = (math.pi / 2.0) * (1.0 - k / n_nose_rings)
        d = NOSE_RADIUS * math.cos(theta)
        z = z_nose_base + NOSE_RADIUS * math.sin(theta)
        # Smooth corner radius peaking mid-nose and blending to 0 at both flat joins
        c_r = d * math.sin(theta)
        nose_rings.append(
            _rounded_rect_ring(hx_inner + d, y_inner_lo - d, y_inner_hi + d, z, c_r, n_corner)
        )

    # 2. Crisp rectangular cross-sections along the body and rear slant
    body_rects: list[list[Vec3]] = [_rect4(hx_outer, y_bot, y_top, z_nose_base)]
    if slant_deg > 1e-6:
        body_rects.append(_rect4(hx_outer, y_bot, y_top, slant_run))
    body_rects.append(_rect4(hx_outer, y_bot, y_rear_top, 0.0))

    tris: list[Triangle] = []
    tris.extend(_cap_rect4(front_rect, outward_pos_z=True))
    tris.extend(_stitch_rect_to_rounded(front_rect, nose_rings[0], n_corner, rect_is_front=True))
    for a, b in zip(nose_rings, nose_rings[1:]):
        tris.extend(_stitch_rings(a, b))
    tris.extend(_stitch_rect_to_rounded(body_rects[0], nose_rings[-1], n_corner, rect_is_front=False))
    for a, b in zip(body_rects, body_rects[1:]):
        tris.extend(_stitch_rings(a, b))
    tris.extend(_cap_rect4(body_rects[-1], outward_pos_z=False))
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
