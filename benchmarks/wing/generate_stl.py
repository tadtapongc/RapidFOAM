#!/usr/bin/env python3
"""Analytic watertight ASCII STL generator for 3D NACA 4-digit inverted wings.

Generates closed, outward-oriented manifold ASCII STLs in RapidFOAM's default
coordinate convention:
  - Flow axis:    -z  (leading edge toward +z, trailing edge toward -z)
  - Up axis:      +y  (downforce = -y; ground plane at y = 0.0)
  - Span axis:    +x  (symmetry plane at x = 0.0, half-wing x in [0, half_span])

Supports symmetric (e.g. NACA 0012) and cambered (e.g. NACA 4412) airfoils,
inverted for automotive downforce (camber bulges downward toward -y, positive
``aoa_deg`` pitches the leading edge downward toward -y so freestream along -z
generates downforce in -y).

Besides NACA 4-digit codes, ``code`` may name a tabulated profile in
``benchmarks/wing/profiles/<name>.json`` (published x/c, y/c coordinates of the
suction and pressure surfaces, already inverted and at the source's reference
incidence). Those sections are smoothed with a centripetal Catmull-Rom spline
through the published points and capped with a suction/pressure "ladder"
triangulation, which stays valid for profiles that are not star-shaped.

Optionally emits a separate watertight rectangular ``endplate.stl`` at the
wingtip (x = half_span), with the wing extending slightly into the endplate
inner face so ``snappyHexMesh`` resolves the junction cleanly with zero leaks.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "src"))

from rapidfoam.geometry.stl import Triangle, write_stl

Vec3 = tuple[float, float, float]

PROFILES_DIR = Path(__file__).resolve().parent / "profiles"


def _is_naca4(code: str) -> bool:
    return len(code) == 4 and code.isdigit()


def load_profile(name: str) -> dict:
    """Load tabulated profile ``name`` from ``benchmarks/wing/profiles/<name>.json``."""
    path = PROFILES_DIR / f"{name}.json"
    if not path.is_file():
        raise ValueError(
            f"Unknown wing profile {name!r}: expected a 4-digit NACA code or a file in {PROFILES_DIR}"
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    suction = [(float(x), float(y)) for x, y in data["suction"]]
    pressure = [(float(x), float(y)) for x, y in data["pressure"]]
    if len(suction) != len(pressure) or len(suction) < 3:
        raise ValueError(f"Profile {name!r}: suction and pressure need the same number (>= 3) of points")
    if suction[0] != pressure[0]:
        raise ValueError(f"Profile {name!r}: both surfaces must start at the same leading-edge point")
    return {**data, "suction": suction, "pressure": pressure}


def _catmull_rom_open(points: list[tuple[float, float]], subdivisions: int) -> list[tuple[float, float]]:
    """Insert ``subdivisions`` points per segment on a centripetal Catmull-Rom spline.

    Every input point is kept exactly; the curve passes through all of them. End
    segments use a mirrored phantom point, so the ends are not extrapolated wildly.
    """
    if subdivisions <= 0 or len(points) < 3:
        return list(points)

    def mirror(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
        return (2.0 * a[0] - b[0], 2.0 * a[1] - b[1])

    ext = [mirror(points[0], points[1])] + list(points) + [mirror(points[-1], points[-2])]

    def knot(t: float, a: tuple[float, float], b: tuple[float, float]) -> float:
        return t + max(math.hypot(b[0] - a[0], b[1] - a[1]), 1e-12) ** 0.5

    out: list[tuple[float, float]] = [points[0]]
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        t0 = 0.0
        t1 = knot(t0, p0, p1)
        t2 = knot(t1, p1, p2)
        t3 = knot(t2, p2, p3)
        for s in range(1, subdivisions + 1):
            t = t1 + (t2 - t1) * s / (subdivisions + 1)
            a1 = [((t1 - t) * p0[k] + (t - t0) * p1[k]) / (t1 - t0) for k in (0, 1)]
            a2 = [((t2 - t) * p1[k] + (t - t1) * p2[k]) / (t2 - t1) for k in (0, 1)]
            a3 = [((t3 - t) * p2[k] + (t - t2) * p3[k]) / (t3 - t2) for k in (0, 1)]
            b1 = [((t2 - t) * a1[k] + (t - t0) * a2[k]) / (t2 - t0) for k in (0, 1)]
            b2 = [((t3 - t) * a2[k] + (t - t1) * a3[k]) / (t3 - t1) for k in (0, 1)]
            c = [((t2 - t) * b1[k] + (t - t1) * b2[k]) / (t2 - t1) for k in (0, 1)]
            out.append((c[0], c[1]))
        out.append(p2)
    return out


def table_section(
    name: str,
    *,
    chord: float,
    subdivisions: int = 3,
) -> tuple[list[tuple[float, float]], int]:
    """Return ``(loop_zy, le_index)`` for tabulated profile ``name``.

    The loop runs suction TE -> LE -> pressure TE in RapidFOAM's (z, y) section
    plane (LE at z = +chord/2, TE at z = -chord/2), so both surfaces have
    ``le_index + 1`` points and the blunt trailing edge is the closing segment.
    """
    prof = load_profile(name)
    curve = list(reversed(prof["suction"])) + prof["pressure"][1:]
    curve = _catmull_rom_open(curve, subdivisions)
    le_index = (len(curve) - 1) // 2
    loop = [(0.5 * chord - x * chord, y * chord) for x, y in curve]
    return loop, le_index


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
    return [_tri(v1, v2, v3), _tri(v1, v3, v4)]


def naca4_section(
    code: str,
    *,
    chord: float = 0.30,
    n_pts: int = 60,
    te_thickness: float = 0.0015,
    inverted: bool = True,
) -> list[tuple[float, float]]:
    """Return a closed CCW (in (z, y) where LE is +z, TE is -z) 2D airfoil loop.

    The raw NACA 4-digit formula uses ``s in [0, 1]`` from LE to TE with exact
    closed-form camber line and thickness distribution, thickened slightly at
    the trailing edge to ``te_thickness`` (metres) for clean meshing.
    """
    if len(code) != 4 or not code.isdigit():
        raise ValueError(f"Expected 4-digit NACA code (e.g. '0012' or '4412'), got {code!r}")
    m = int(code[0]) / 100.0
    p = int(code[1]) / 10.0
    t = int(code[2:]) / 100.0
    te_half = max(te_thickness / (2.0 * chord), 0.001)

    # Cosine spacing for dense LE/TE resolution
    ss = [0.5 * (1.0 - math.cos(math.pi * i / n_pts)) for i in range(n_pts + 1)]

    upper: list[tuple[float, float]] = []
    lower: list[tuple[float, float]] = []
    for s in ss:
        # Standard NACA thickness (a4 = -0.1036 gives sharp TE; add linear te_half)
        yt = 5.0 * t * (
            0.2969 * math.sqrt(s)
            - 0.1260 * s
            - 0.3516 * s * s
            + 0.2843 * s * s * s
            - 0.1036 * s * s * s * s
        ) + s * te_half

        if m > 0.0 and 0.0 < p < 1.0:
            if s < p:
                yc = (m / (p * p)) * (2.0 * p * s - s * s)
                dyc = (2.0 * m / (p * p)) * (p - s)
            else:
                yc = (m / ((1.0 - p) ** 2)) * ((1.0 - 2.0 * p) + 2.0 * p * s - s * s)
                dyc = (2.0 * m / ((1.0 - p) ** 2)) * (p - s)
        else:
            yc = 0.0
            dyc = 0.0

        theta = math.atan(dyc)
        xu = s - yt * math.sin(theta)
        yu = yc + yt * math.cos(theta)
        xl = s + yt * math.sin(theta)
        yl = yc - yt * math.cos(theta)

        if inverted:
            yu, yl = -yl, -yu
            xu, xl = xl, xu

        upper.append((xu * chord, yu * chord))
        lower.append((xl * chord, yl * chord))

    # Map local airfoil (x_c from 0..chord, y_c up) into RapidFOAM (z, y):
    # LE at z = +chord/2, TE at z = -chord/2 (so flow in -z hits LE first).
    # Keep a single LE point and distinct upper/lower TE points (blunt TE edge).
    loop_zy: list[tuple[float, float]] = []
    # Trace upper surface from TE -> LE, then lower surface from LE -> TE.
    # In (z, y), TE is at -z and LE is at +z:
    # Going TE_upper (-z, +y) -> LE (+z, 0) -> TE_lower (-z, -y) -> TE_upper (-z, +y)
    # is CLOCKWISE in (z, y), so reversing gives CCW in (z, y) (right-hand rule -> +x).
    for xc, yc in reversed(lower[1:]):
        loop_zy.append((0.5 * chord - xc, yc))
    loop_zy.append((0.5 * chord - upper[0][0], upper[0][1]))
    for xc, yc in upper[1:]:
        loop_zy.append((0.5 * chord - xc, yc))
    return loop_zy


def _rotate_and_place_section(
    loop_zy: list[tuple[float, float]],
    aoa_deg: float,
    ride_height: float | None,
) -> list[tuple[float, float]]:
    """Rotate section nose-down (toward -y) by ``aoa_deg`` and place vertically."""
    # Nose is at +z, tail at -z. Pitching nose DOWN (+z -> -y) is a rotation:
    # z' = z*cos(a) + y*sin(a), y' = -z*sin(a) + y*cos(a)
    rad = math.radians(aoa_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    rotated = [(z * ca + y * sa, -z * sa + y * ca) for z, y in loop_zy]
    if ride_height is not None:
        min_y = min(y for _, y in rotated)
        shift_y = ride_height - min_y
        rotated = [(z, y + shift_y) for z, y in rotated]
    return rotated


def build_wing_triangles(
    code: str,
    *,
    chord: float = 0.30,
    half_span: float = 0.90,
    aoa_deg: float = 8.0,
    ride_height: float | None = None,
    inverted: bool = True,
    n_pts: int = 60,
    te_thickness: float = 0.0015,
    full_span: bool = True,
    tip_embed: float = 0.0,
    subdivisions: int = 3,
) -> list[Triangle]:
    """Return strictly watertight outward-facing triangles for a rectangular 3D wing.

    For a tabulated profile (``code`` not a NACA 4-digit code), ``aoa_deg`` is the
    incidence added to the profile's own reference incidence, and ``inverted``,
    ``n_pts`` and ``te_thickness`` are ignored: the table fixes those.
    """
    if not _is_naca4(code):
        return _build_table_wing_triangles(
            code,
            chord=chord,
            half_span=half_span,
            aoa_deg=aoa_deg,
            ride_height=ride_height,
            full_span=full_span,
            tip_embed=tip_embed,
            subdivisions=subdivisions,
        )
    base = naca4_section(
        code, chord=chord, n_pts=n_pts, te_thickness=te_thickness, inverted=inverted
    )
    sec = _rotate_and_place_section(base, aoa_deg=aoa_deg, ride_height=ride_height)

    # Verify CCW orientation in (z, y): signed area = 0.5 * sum(z_i*y_{i+1} - z_{i+1}*y_i) > 0
    n = len(sec)
    area2 = sum(
        sec[i][0] * sec[(i + 1) % n][1] - sec[(i + 1) % n][0] * sec[i][1]
        for i in range(n)
    )
    if area2 < 0.0:
        sec = list(reversed(sec))

    x_lo = -(half_span + tip_embed) if full_span else 0.0
    x_hi = half_span + tip_embed

    ring_lo: list[Vec3] = [(x_lo, y, z) for z, y in sec]
    ring_hi: list[Vec3] = [(x_hi, y, z) for z, y in sec]

    # Note: In (x, y, z), (z, y) CCW corresponds to cross((0, dy, dz), (1, 0, 0)) pointing OUTWARD!
    # Check: at top (+y), moving in +z -> (0, 0, +1). Cross((+1,0,0), (0,0,+1)) = (0, -1, 0) (inward);
    # Cross((0,0,+1), (+1,0,0)) = (0, +1, 0) (outward!).
    # Wait: in (z, y) CCW, top edge moves from +z (LE) toward -z (TE) -> dz < 0!
    # Let's check: (0, 0, -1) x (+1, 0, 0) = (0, -1, 0) inward -> so (+1, 0, 0) x (0, 0, -1) = (0, +1, 0) OUTWARD!
    # Therefore quad (ring_lo[i], ring_hi[i], ring_hi[j], ring_lo[j]) has normal:
    # (ring_hi[i] - ring_lo[i]) x (ring_hi[j] - ring_lo[i]) = (+x) x (0, dy, dz) -> OUTWARD!
    tris: list[Triangle] = []
    for i in range(n):
        j = (i + 1) % n
        tris.extend(_quad(ring_lo[i], ring_hi[i], ring_hi[j], ring_lo[j]))

    # Cap both ends using an interior centroid point (airfoil is star-shaped around mid-chord)
    cz = sum(z for z, _ in sec) / n
    cy = sum(y for _, y in sec) / n
    c_lo: Vec3 = (x_lo, cy, cz)
    c_hi: Vec3 = (x_hi, cy, cz)
    for i in range(n):
        j = (i + 1) % n
        # x_hi cap needs +x normal: (ring_hi[i]-c_hi) x (ring_hi[j]-c_hi):
        # At top (+y), moving to -z: (0,+1,0) x (0,0,-1) = (-1,0,0) (-x!), so reverse for +x!
        tris.append(_tri(c_hi, ring_hi[j], ring_hi[i]))
        # x_lo cap needs -x normal:
        tris.append(_tri(c_lo, ring_lo[i], ring_lo[j]))

    return tris


def _build_table_wing_triangles(
    name: str,
    *,
    chord: float,
    half_span: float,
    aoa_deg: float,
    ride_height: float | None,
    full_span: bool,
    tip_embed: float,
    subdivisions: int,
) -> list[Triangle]:
    """Extrude a tabulated section along span; cap the ends with a ladder triangulation."""
    loop, le = table_section(name, chord=chord, subdivisions=subdivisions)
    sec = _rotate_and_place_section(loop, aoa_deg=aoa_deg, ride_height=ride_height)
    x_lo = -(half_span + tip_embed) if full_span else 0.0
    return _extrude_table_section(sec, le, x_lo, half_span + tip_embed)


def _deflect_section(
    loop_zy: list[tuple[float, float]],
    deflection_deg: float,
    pivot_zy: tuple[float, float],
) -> list[tuple[float, float]]:
    """Rotate a section about ``pivot_zy``; positive ``deflection_deg`` raises the trailing edge (+y)."""
    rad = math.radians(deflection_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    pz, py = pivot_zy
    return [
        (pz + (z - pz) * ca + (y - py) * sa, py - (z - pz) * sa + (y - py) * ca)
        for z, y in loop_zy
    ]


def multi_element_sections(
    elements: list[dict],
    *,
    chord: float,
    aoa_deg: float = 0.0,
    ride_height: float | None = None,
    subdivisions: int = 3,
) -> dict[str, tuple[list[tuple[float, float]], int]]:
    """Return ``{name: (section_zy, le_index)}`` for a multi-element wing.

    Each element is ``{"name", "code", "deflection_deg"?, "pivot"?}``: ``code`` is a
    tabulated profile whose x/c, y/c are given in one frame shared by all elements
    (``chord`` is that frame's reference chord), so the published gaps and overlaps
    are kept exactly. ``deflection_deg`` rotates an element about ``pivot`` (x/c, y/c in
    the same frame); positive raises its trailing edge. The whole wing is then pitched
    by ``aoa_deg`` and moved up as one body so its lowest point sits at ``ride_height``.
    """
    if not elements:
        raise ValueError("multi-element wing needs at least one element")
    sections: dict[str, tuple[list[tuple[float, float]], int]] = {}
    for el in elements:
        name = str(el["name"])
        if name in sections:
            raise ValueError(f"duplicate wing element name {name!r}")
        code = str(el["code"])
        if _is_naca4(code):
            raise ValueError(f"wing element {name!r}: multi-element wings need tabulated profiles, not NACA {code}")
        loop, le = table_section(code, chord=chord, subdivisions=subdivisions)
        deflection = float(el.get("deflection_deg", 0.0))
        if deflection:
            if "pivot" not in el:
                raise ValueError(f"wing element {name!r}: a deflection needs a pivot (x/c, y/c)")
            px, py = (float(v) for v in el["pivot"])
            loop = _deflect_section(loop, deflection, (0.5 * chord - px * chord, py * chord))
        sections[name] = (_rotate_and_place_section(loop, aoa_deg=aoa_deg, ride_height=None), le)
    if ride_height is not None:
        shift = ride_height - min(y for sec, _ in sections.values() for _, y in sec)
        sections = {n: ([(z, y + shift) for z, y in sec], le) for n, (sec, le) in sections.items()}
    return sections


def build_multi_element_triangles(
    elements: list[dict],
    *,
    chord: float,
    half_span: float,
    aoa_deg: float = 0.0,
    ride_height: float | None = None,
    full_span: bool = True,
    tip_embed: float = 0.0,
    subdivisions: int = 3,
) -> dict[str, list[Triangle]]:
    """Return watertight triangles per element (see :func:`multi_element_sections`)."""
    sections = multi_element_sections(
        elements, chord=chord, aoa_deg=aoa_deg, ride_height=ride_height, subdivisions=subdivisions
    )
    x_lo = -(half_span + tip_embed) if full_span else 0.0
    return {
        name: _extrude_table_section(sec, le, x_lo, half_span + tip_embed)
        for name, (sec, le) in sections.items()
    }


def _extrude_table_section(
    sec: list[tuple[float, float]],
    le: int,
    x_lo: float,
    x_hi: float,
) -> list[Triangle]:
    """Extrude a placed tabulated section from ``x_lo`` to ``x_hi`` with ladder end caps."""
    n = len(sec)
    area2 = sum(sec[i][0] * sec[(i + 1) % n][1] - sec[(i + 1) % n][0] * sec[i][1] for i in range(n))
    ccw = area2 > 0.0

    ring_lo: list[Vec3] = [(x_lo, y, z) for z, y in sec]
    ring_hi: list[Vec3] = [(x_hi, y, z) for z, y in sec]

    tris: list[Triangle] = []
    for i in range(n):
        j = (i + 1) % n
        if ccw:
            tris.extend(_quad(ring_lo[i], ring_hi[i], ring_hi[j], ring_lo[j]))
        else:
            tris.extend(_quad(ring_lo[j], ring_hi[j], ring_hi[i], ring_lo[i]))

    # Ladder caps: pair suction point le-k with pressure point le+k, from the LE
    # (shared point, so the first cell is a triangle) to the blunt TE segment.
    cells: list[tuple[int, int, int]] = []
    for k in range(le):
        s_a, s_b = le - k, le - k - 1
        p_a, p_b = le + k, le + k + 1
        cells.append((s_a, s_b, p_b))
        if k > 0:
            cells.append((s_a, p_b, p_a))
    for ring, sign in ((ring_hi, 1.0), (ring_lo, -1.0)):
        for a, b, c in cells:
            tri = _tri(ring[a], ring[b], ring[c])
            if tri[0][0] * sign < 0.0:
                tri = _tri(ring[a], ring[c], ring[b])
            tris.append(tri)
    return tris


def _box_triangles(
    x0: float, x1: float, y0: float, y1: float, z0: float, z1: float
) -> list[Triangle]:
    """Return watertight outward-facing triangles for an axis-aligned box."""
    p000 = (x0, y0, z0)
    p100 = (x1, y0, z0)
    p110 = (x1, y1, z0)
    p010 = (x0, y1, z0)
    p001 = (x0, y0, z1)
    p101 = (x1, y0, z1)
    p111 = (x1, y1, z1)
    p011 = (x0, y1, z1)
    tris: list[Triangle] = []
    tris.extend(_quad(p001, p101, p111, p011))  # +z
    tris.extend(_quad(p100, p000, p010, p110))  # -z
    tris.extend(_quad(p101, p100, p110, p111))  # +x
    tris.extend(_quad(p000, p001, p011, p010))  # -x
    tris.extend(_quad(p011, p111, p110, p010))  # +y
    tris.extend(_quad(p000, p100, p101, p001))  # -y
    return tris


def generate_wing_stls(
    out_dir: str | Path,
    *,
    code: str = "0012",
    chord: float = 0.30,
    half_span: float = 0.90,
    aoa_deg: float = 8.0,
    ride_height: float | None = None,
    inverted: bool = True,
    te_thickness: float = 0.0015,
    endplate: dict | None = None,
    elements: list[dict] | None = None,
) -> dict[str, Path]:
    """Generate watertight wing (+ optional endplate) ASCII STLs into ``out_dir``.

    With ``elements`` (a multi-element wing, see :func:`multi_element_sections`) each
    element is written to ``<name>.stl`` and ``code``, ``inverted`` and
    ``te_thickness`` are ignored; otherwise the single wing goes to ``wing.stl``.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    tip_embed = 0.002 if endplate else 0.0
    if elements:
        parts = build_multi_element_triangles(
            elements,
            chord=chord,
            half_span=half_span,
            aoa_deg=aoa_deg,
            ride_height=ride_height,
            full_span=True,
            tip_embed=tip_embed,
        )
    else:
        parts = {
            "wing": build_wing_triangles(
                code,
                chord=chord,
                half_span=half_span,
                aoa_deg=aoa_deg,
                ride_height=ride_height,
                inverted=inverted,
                te_thickness=te_thickness,
                full_span=True,
                tip_embed=tip_embed,
            )
        }
    for name, tris in parts.items():
        path = out / f"{name}.stl"
        write_stl(path, name, tris)
        paths[name] = path
    wing_tris = [t for tris in parts.values() for t in tris]

    if endplate:
        ep_t = float(endplate.get("thickness", 0.005))
        ep_z_lo = float(endplate.get("z_min", -0.55 * chord))
        ep_z_hi = float(endplate.get("z_max", 0.55 * chord))
        ys = [v[1] for _, v1, v2, v3 in wing_tris for v in (v1, v2, v3)]
        ep_y_lo = float(endplate.get("y_min", max(0.005, min(ys) - 0.015)))
        ep_y_hi = float(endplate.get("y_max", max(ys) + 0.040))
        ep_tris = _box_triangles(half_span, half_span + ep_t, ep_y_lo, ep_y_hi, ep_z_lo, ep_z_hi)
        ep_path = out / "endplate.stl"
        write_stl(ep_path, "endplate", ep_tris)
        paths["endplate"] = ep_path

    return paths


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate watertight 3D wing STL (NACA 4-digit or tabulated).")
    parser.add_argument(
        "--code", default="0012",
        help="4-digit NACA code (e.g. 0012, 4412) or a profile name in benchmarks/wing/profiles (e.g. tyrrell026)",
    )
    parser.add_argument("--chord", type=float, default=0.30)
    parser.add_argument("--half-span", type=float, default=0.90)
    parser.add_argument("--aoa", type=float, default=8.0)
    parser.add_argument("--ride-height", type=float, default=None)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()

    paths = generate_wing_stls(
        args.out_dir,
        code=args.code,
        chord=args.chord,
        half_span=args.half_span,
        aoa_deg=args.aoa,
        ride_height=args.ride_height,
    )
    for stem, path in paths.items():
        print(f"  ✓ {stem}: {path}")


if __name__ == "__main__":
    main()
