#!/usr/bin/env python3
"""Where on a patch the prism layers are lost: first-cell heights binned by position.

Stage A of the endplate layer study (notes/endplate_layers.md). For every face of one
wall patch (the *subject*, e.g. ``endplate``) it takes the first wall-cell height from
``wall_cells.py`` and groups the faces two ways:

* by distance from the nearest face of another patch (the *reference*, e.g. ``wing``),
  which tests whether the loss sits at the junction between the two;
* by side: the two large faces of a plate (``face +x`` / ``face -x``, named by the
  direction the fluid lies in) and its rim, split by the rim's outward direction.

Per group it reports the area share, the in-band share (first cell within 1.5 x the
target either way, as in ``wall_cells.py``), the near-target share and the median
first cell over the target.

Copied into a case with ``wall_cells.py`` and run on the cluster, so it is stdlib only,
annotation-free and Python 3.6 compatible.

Usage:  python3 layer_map.py <case_dir> <subject> <reference> <target_m> [bins_mm]
bins_mm is a comma-separated list of distance-bin edges (default 2,5,10,20,50).
Writes <case_dir>/meshDiagnostics/layer_map_<subject>.json and prints the tables.
"""

import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (HERE, os.path.join(HERE, "..", "cfmesh")):
    if os.path.isfile(os.path.join(_p, "wall_cells.py")) and _p not in sys.path:
        sys.path.insert(0, _p)

import wall_cells  # noqa: E402

DEFAULT_BINS_MM = (2.0, 5.0, 10.0, 20.0, 50.0)
AXES = "xyz"
GRID_CELL_M = 0.01  # hash-grid cell; the nearest-point search is exact whatever its size


class _Grid(object):
    """A uniform hash grid of points, for nearest-point distances."""

    def __init__(self, points, cell):
        self.cell = cell
        self.buckets = {}
        for p in points:
            self.buckets.setdefault(self._key(p), []).append(p)

    def _key(self, p):
        return (int(math.floor(p[0] / self.cell)), int(math.floor(p[1] / self.cell)),
                int(math.floor(p[2] / self.cell)))

    def nearest(self, p, limit):
        """Distance to the nearest stored point, or inf if none is within ``limit`` metres."""
        k = self._key(p)
        best = float("inf")
        max_rings = int(math.ceil(limit / self.cell)) + 1
        for ring in range(max_rings + 1):
            # Points in ring r are at least (r - 1) * cell away; stop once that cannot win.
            if best < (ring - 1) * self.cell:
                break
            for i in range(-ring, ring + 1):
                for j in range(-ring, ring + 1):
                    if abs(i) == ring or abs(j) == ring:
                        ms = range(-ring, ring + 1)
                    else:
                        ms = (-ring, ring) if ring else (0,)
                    for m in ms:
                        for q in self.buckets.get((k[0] + i, k[1] + j, k[2] + m), ()):
                            d = (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2
                            if d < best * best:
                                best = math.sqrt(d)
        return best if best <= limit else float("inf")


def distance_label(d_m, edges_mm):
    """Bin label for a distance in metres, e.g. '<2 mm', '2-5 mm', '>=50 mm'."""
    d_mm = d_m * 1000.0
    lo = 0.0
    for edge in edges_mm:
        if d_mm < edge:
            return "<%g mm" % edge if lo == 0.0 else "%g-%g mm" % (lo, edge)
        lo = edge
    return ">=%g mm" % lo


def plate_axis(rows):
    """Index of the axis the subject's faces mostly face along (area-weighted |n|)."""
    acc = [0.0, 0.0, 0.0]
    for _h, area, _c, n in rows:
        for i in range(3):
            acc[i] += area * abs(n[i])
    return acc.index(max(acc))


def side_label(normal, axis, face_cos=0.7):
    """'face +x' etc. for faces along the plate axis, 'rim +y' etc. for the rest.

    Named by the direction the fluid lies in, i.e. minus the boundary normal.
    """
    fluid = (-normal[0], -normal[1], -normal[2])
    if abs(fluid[axis]) >= face_cos:
        return "face %s%s" % ("+" if fluid[axis] > 0 else "-", AXES[axis])
    others = [i for i in range(3) if i != axis]
    i = max(others, key=lambda k: abs(fluid[k]))
    return "rim %s%s" % ("+" if fluid[i] > 0 else "-", AXES[i])


def group_stats(items, target, factor=wall_cells.NEAR_TARGET_FACTOR):
    """Summary of [(h, area)] against the target: area, in-band, near-target, median h/target."""
    area = sum(a for _h, a in items)
    if area <= 0:
        return {"faces": len(items), "area_m2": 0.0}
    band = sum(a for h, a in items if target / factor <= h <= factor * target)
    near = sum(a for h, a in items if h <= factor * target)
    p50 = wall_cells._weighted_quantile(sorted(items), 0.5)
    return {
        "faces": len(items),
        "area_m2": area,
        "in_band_area_fraction": band / area,
        "near_target_area_fraction": near / area,
        "p50_over_target": (p50 / target) if p50 is not None else None,
    }


def layer_map(rows_subject, ref_centres, target, edges_mm=DEFAULT_BINS_MM):
    """Group subject faces by distance to the reference patch and by side."""
    limit = edges_mm[-1] / 1000.0
    grid = _Grid(ref_centres, GRID_CELL_M)
    axis = plate_axis(rows_subject)
    by_distance, by_side = {}, {}
    total_area = 0.0
    for h, area, c, n in rows_subject:
        total_area += area
        by_distance.setdefault(distance_label(grid.nearest(c, limit), edges_mm), []).append((h, area))
        by_side.setdefault(side_label(n, axis), []).append((h, area))

    def table(groups, order):
        out = []
        for name in order:
            if name not in groups:
                continue
            entry = group_stats(groups[name], target)
            entry["group"] = name
            entry["area_share"] = entry["area_m2"] / total_area if total_area else None
            out.append(entry)
        return out

    labels = [distance_label((e - 1e-9) / 1000.0, edges_mm) for e in edges_mm]
    labels.append(distance_label(edges_mm[-1] / 1000.0, edges_mm))
    return {
        "target_m": target,
        "plate_axis": AXES[axis],
        "bins_mm": list(edges_mm),
        "overall": group_stats([(h, a) for h, a, _c, _n in rows_subject], target),
        "by_distance": table(by_distance, labels),
        "by_side": table(by_side, sorted(by_side)),
    }


def _print_table(title, rows):
    print(title)
    print("  %-12s %7s %7s %9s %9s %9s" % ("group", "faces", "area%", "in-band%", "near%", "h50/tgt"))
    for r in rows:
        print("  %-12s %7d %7.1f %9.1f %9.1f %9.2f" % (
            r["group"], r["faces"], 100 * (r.get("area_share") or 0.0),
            100 * r.get("in_band_area_fraction", 0.0), 100 * r.get("near_target_area_fraction", 0.0),
            r.get("p50_over_target") or 0.0))


def main(argv):
    if len(argv) < 5:
        print(__doc__)
        return 2
    case_dir, subject, reference, target = argv[1], argv[2], argv[3], float(argv[4])
    edges = tuple(float(x) for x in argv[5].split(",")) if len(argv) > 5 else DEFAULT_BINS_MM
    rows = wall_cells.wall_cell_heights(case_dir, geometry=True)
    for name in (subject, reference):
        if name not in rows:
            print("patch %r is not a wall patch of this mesh (have %s)" % (name, sorted(rows)))
            return 1
    report = layer_map(rows[subject], [c for _h, _a, c, _n in rows[reference]], target, edges)
    report.update({"case": os.path.basename(os.path.abspath(case_dir)), "subject": subject,
                   "reference": reference})
    out_dir = os.path.join(case_dir, "meshDiagnostics")
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    with open(os.path.join(out_dir, "layer_map_%s.json" % subject), "w") as fh:
        json.dump(report, fh, indent=2, sort_keys=True)
    o = report["overall"]
    print("%s: %d faces, in-band %.1f %%, plate axis %s" % (
        subject, o["faces"], 100 * o.get("in_band_area_fraction", 0.0), report["plate_axis"]))
    _print_table("by distance to %s:" % reference, report["by_distance"])
    _print_table("by side:", report["by_side"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
