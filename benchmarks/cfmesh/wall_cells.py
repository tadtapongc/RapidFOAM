#!/usr/bin/env python3
"""First wall-cell heights of an OpenFOAM mesh, for any mesher.

Part of the cfMesh experiment (benchmarks/cfmesh/README.md). snappyHexMesh reports
layer coverage through its nSurfaceLayers field; cfMesh writes no such field, so
both meshers are measured here the same way: for every face of every wall patch,
the height of the cell on it, h = 2 * (face centre - cell centre) . n. For a prism
or hex layer cell this is the cell's wall-normal thickness. A face whose first cell
is close to the requested first-layer thickness has a layer; one whose first cell
is a castellated cell many times thicker has none.

Copied into a case and run on the cluster after the mesh is complete, so it is
stdlib only, annotation-free and Python 3.6 compatible. Reads ASCII or binary
(LSB, 32/64-bit label and scalar) constant/polyMesh.

Usage:  python3 wall_cells.py <case_dir> [targets.json]
targets.json maps a patch name to its requested first-layer thickness in metres.
Writes <case_dir>/meshDiagnostics/wall_cells.json and prints a short table.
"""

import array
import json
import math
import os
import re
import sys

NEAR_TARGET_FACTOR = 1.5  # a first cell up to 1.5 x the target counts as "at the target"

_COUNT_RE = re.compile(rb"(\d+)\s*\(")
_ITEM_RE = re.compile(rb"\(([^()]*)\)")
_FACE_RE = re.compile(rb"(\d+)\s*\(([^()]*)\)")


def _read(path):
    with open(path, "rb") as fh:
        return fh.read()


def _header(data):
    """Return (format, class, label_bytes, scalar_bytes, end_of_header)."""
    start = data.find(b"FoamFile")
    if start < 0:
        raise ValueError("no FoamFile header")
    end = data.find(b"}", start)
    head = data[start:end]
    fmt = re.search(rb"format\s+(\w+)\s*;", head)
    cls = re.search(rb"class\s+(\w+)\s*;", head)
    lab = re.search(rb"label\s*=\s*(\d+)", head)
    sca = re.search(rb"scalar\s*=\s*(\d+)", head)
    return (
        fmt.group(1).decode() if fmt else "ascii",
        cls.group(1).decode() if cls else "",
        int(lab.group(1)) // 8 if lab else 4,
        int(sca.group(1)) // 8 if sca else 8,
        end + 1,
    )


def _typecode(nbytes, integer):
    if integer:
        for code in ("i", "l", "q"):
            if array.array(code).itemsize == nbytes:
                return code
    else:
        for code in ("f", "d"):
            if array.array(code).itemsize == nbytes:
                return code
    raise ValueError("unsupported item size %d" % nbytes)


def _binary_list(data, pos, nbytes, integer, width=1):
    """Read one binary list starting at or after pos; return (array, next_pos)."""
    m = _COUNT_RE.search(data, pos)
    if m is None:
        raise ValueError("binary list not found")
    n = int(m.group(1))
    start = m.end()
    stop = start + n * width * nbytes
    arr = array.array(_typecode(nbytes, integer))
    arr.frombytes(data[start:stop])
    if sys.byteorder != "little":
        arr.byteswap()
    return arr, stop + 1


def _ascii_flat(data, pos, integer):
    """Read an ASCII list of numbers, e.g. a labelList; return (array, next_pos)."""
    m = _COUNT_RE.search(data, pos)
    if m is None:
        raise ValueError("ascii list not found")
    close = data.find(b")", m.end())
    tokens = data[m.end():close].split()
    if integer:
        arr = array.array("q", [int(t) for t in tokens])
    else:
        arr = array.array("d", [float(t) for t in tokens])
    if len(arr) != int(m.group(1)):
        raise ValueError("ascii list length mismatch")
    return arr, close + 1


def read_labels(path):
    data = _read(path)
    fmt, _cls, lb, _sb, pos = _header(data)
    if fmt == "binary":
        return _binary_list(data, pos, lb, True)[0]
    return _ascii_flat(data, pos, True)[0]


def read_points(path):
    data = _read(path)
    fmt, _cls, _lb, sb, pos = _header(data)
    if fmt == "binary":
        return _binary_list(data, pos, sb, False, width=3)[0]
    m = _COUNT_RE.search(data, pos)
    n = int(m.group(1))
    out = array.array("d")
    for i, item in enumerate(_ITEM_RE.finditer(data, m.end())):
        if i >= n:
            break
        out.extend(float(t) for t in item.group(1).split())
    if len(out) != 3 * n:
        raise ValueError("points length mismatch")
    return out


def read_faces(path):
    """Return (offsets, labels): face f uses labels[offsets[f]:offsets[f + 1]]."""
    data = _read(path)
    fmt, cls, lb, _sb, pos = _header(data)
    if cls == "faceCompactList":
        if fmt == "binary":
            offsets, pos = _binary_list(data, pos, lb, True)
            labels, _pos = _binary_list(data, pos, lb, True)
        else:
            offsets, pos = _ascii_flat(data, pos, True)
            labels, _pos = _ascii_flat(data, pos, True)
        return offsets, labels
    m = _COUNT_RE.search(data, pos)
    n = int(m.group(1))
    offsets = array.array("q", [0])
    labels = array.array("q")
    for i, item in enumerate(_FACE_RE.finditer(data, m.end())):
        if i >= n:
            break
        labels.extend(int(t) for t in item.group(2).split())
        offsets.append(len(labels))
    if len(offsets) != n + 1:
        raise ValueError("faces length mismatch")
    return offsets, labels


def read_boundary(path):
    """Return [(name, type, nFaces, startFace)] from an ASCII boundary file."""
    text = _read(path).decode("utf-8", "replace")
    text = text[text.find("}", text.find("FoamFile")) + 1:]
    patches = []
    for m in re.finditer(r"([^\s{}()]+)\s*\{([^{}]*)\}", text):
        body = m.group(2)
        ptype = re.search(r"\btype\s+(\w+)\s*;", body)
        nfaces = re.search(r"\bnFaces\s+(\d+)\s*;", body)
        start = re.search(r"\bstartFace\s+(\d+)\s*;", body)
        if ptype and nfaces and start:
            patches.append((m.group(1), ptype.group(1), int(nfaces.group(1)), int(start.group(1))))
    return patches


def _face_geometry(f, offsets, labels, pts):
    """Return (centre, area_vector) of face f (fan about the point average)."""
    a, b = offsets[f], offsets[f + 1]
    idx = labels[a:b]
    n = len(idx)
    cx = cy = cz = 0.0
    for p in idx:
        cx += pts[3 * p]
        cy += pts[3 * p + 1]
        cz += pts[3 * p + 2]
    cx /= n
    cy /= n
    cz /= n
    ax = ay = az = 0.0
    for k in range(n):
        p, q = idx[k], idx[(k + 1) % n]
        ux, uy, uz = pts[3 * p] - cx, pts[3 * p + 1] - cy, pts[3 * p + 2] - cz
        vx, vy, vz = pts[3 * q] - cx, pts[3 * q + 1] - cy, pts[3 * q + 2] - cz
        ax += 0.5 * (uy * vz - uz * vy)
        ay += 0.5 * (uz * vx - ux * vz)
        az += 0.5 * (ux * vy - uy * vx)
    return (cx, cy, cz), (ax, ay, az)


def _weighted_quantile(pairs, q):
    """pairs: sorted [(value, weight)]; return the weighted q-quantile."""
    total = sum(w for _v, w in pairs)
    if total <= 0:
        return None
    acc = 0.0
    for v, w in pairs:
        acc += w
        if acc >= q * total:
            return v
    return pairs[-1][0]


def wall_cell_heights(case_dir, geometry=False):
    """Return {patch: [(height, area), ...]} for every wall patch of the mesh.

    With ``geometry=True`` each row is ``(height, area, centre, unit_normal)``; the normal
    points out of the fluid, as OpenFOAM's boundary faces do.
    """
    mesh = os.path.join(case_dir, "constant", "polyMesh")
    pts = read_points(os.path.join(mesh, "points"))
    offsets, labels = read_faces(os.path.join(mesh, "faces"))
    owner = read_labels(os.path.join(mesh, "owner"))
    neighbour = read_labels(os.path.join(mesh, "neighbour"))
    walls = [p for p in read_boundary(os.path.join(mesh, "boundary")) if p[1] == "wall"]

    n_cells = (max(owner) + 1) if len(owner) else 0
    wanted = bytearray(n_cells)
    for _name, _t, nfaces, start in walls:
        for f in range(start, start + nfaces):
            wanted[owner[f]] = 1

    # Area-weighted face-centre average of each wanted cell (its approximate centroid).
    acc = {}
    n_internal = len(neighbour)
    for f in range(len(owner)):
        o = owner[f]
        nb = neighbour[f] if f < n_internal else -1
        if not wanted[o] and not (nb >= 0 and wanted[nb]):
            continue
        c, av = _face_geometry(f, offsets, labels, pts)
        area = math.sqrt(av[0] * av[0] + av[1] * av[1] + av[2] * av[2])
        for cell in (o, nb):
            if cell >= 0 and wanted[cell]:
                s = acc.get(cell)
                if s is None:
                    s = acc[cell] = [0.0, 0.0, 0.0, 0.0]
                s[0] += area * c[0]
                s[1] += area * c[1]
                s[2] += area * c[2]
                s[3] += area

    result = {}
    for name, _t, nfaces, start in walls:
        rows = []
        for f in range(start, start + nfaces):
            c, av = _face_geometry(f, offsets, labels, pts)
            area = math.sqrt(av[0] * av[0] + av[1] * av[1] + av[2] * av[2])
            s = acc.get(owner[f])
            if area <= 0 or s is None or s[3] <= 0:
                continue
            cc = (s[0] / s[3], s[1] / s[3], s[2] / s[3])
            h = 2.0 * ((c[0] - cc[0]) * av[0] + (c[1] - cc[1]) * av[1] + (c[2] - cc[2]) * av[2]) / area
            if geometry:
                rows.append((abs(h), area, c, (av[0] / area, av[1] / area, av[2] / area)))
            else:
                rows.append((abs(h), area))
        result[name] = rows
    return result


def summarise(heights, targets):
    """Per-patch summary of first-cell heights against the requested first layer."""
    out = {}
    for name, rows in heights.items():
        rows = sorted(rows)
        area = sum(a for _h, a in rows)
        entry = {
            "faces": len(rows),
            "area_m2": area,
            "h_p10_m": _weighted_quantile(rows, 0.10),
            "h_p50_m": _weighted_quantile(rows, 0.50),
            "h_p90_m": _weighted_quantile(rows, 0.90),
        }
        target = targets.get(name)
        if target and area > 0:
            near = sum(a for h, a in rows if h <= NEAR_TARGET_FACTOR * target)
            entry["target_m"] = target
            entry["near_target_area_fraction"] = near / area
            # Two-sided: within a factor NEAR_TARGET_FACTOR of the target either way, so a first
            # cell much thinner than asked (y+ far below target) does not count either.
            band = sum(a for h, a in rows if target / NEAR_TARGET_FACTOR <= h <= NEAR_TARGET_FACTOR * target)
            entry["in_band_area_fraction"] = band / area
            entry["p50_over_target"] = entry["h_p50_m"] / target if entry["h_p50_m"] else None
        out[name] = entry
    return out


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    case_dir = argv[1]
    targets = {}
    if len(argv) > 2 and os.path.isfile(argv[2]):
        with open(argv[2]) as fh:
            targets = json.load(fh)
    summary = summarise(wall_cell_heights(case_dir), targets)
    report = {"near_target_factor": NEAR_TARGET_FACTOR, "patches": summary}
    out_dir = os.path.join(case_dir, "meshDiagnostics")
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    with open(os.path.join(out_dir, "wall_cells.json"), "w") as fh:
        json.dump(report, fh, indent=2, sort_keys=True)
    for name in sorted(summary):
        e = summary[name]
        frac = e.get("near_target_area_fraction")
        print("%-24s faces %9d  h50 %.3e m  near-target %s" % (
            name, e["faces"], e["h_p50_m"] or 0.0, "-" if frac is None else "%.1f %%" % (100 * frac)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
