"""Unit tests for near-wall y+ reading and target verification."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rapidfoam.postproc.yplus import (
    check_yplus_target,
    find_yplus_files,
    read_vtk_polydata,
    read_yplus,
    read_yplus_distribution,
    yplus_distribution,
)

# Two unit squares and a 2 x 1 rectangle (areas 1, 1, 2) with y+ 3, 20 and 50.
VTK_CLASSIC = """# vtk DataFile Version 2.0
sampleSurface
ASCII
DATASET POLYDATA
POINTS 8 float
0 0 0  1 0 0  1 1 0  0 1 0
2 0 0  2 1 0  4 0 0  4 1 0
POLYGONS 3 15
4 0 1 2 3
4 1 4 5 2
4 4 6 7 5
CELL_DATA 3
FIELD attributes 1
yPlus 1 3 float
3 20 50
"""

# The layout OpenFOAM v2606 wrote on the cluster (job 339080, 2026-12-15): a TimeValue
# field before POINTS, and the cell data as a FieldData array.
VTK_V2606 = """# vtk DataFile Version 2.0
time='40'
ASCII
DATASET POLYDATA
FIELD FieldData 1
TimeValue 1 1 float
40
POINTS 8 float
0 0 0 1 0 0 1 1 0 0 1 0 2 0 0 2 1 0 4 0 0 4 1 0
POLYGONS 3 15
4 0 1 2 3
4 1 4 5 2
4 4 6 7 5

CELL_DATA 3
FIELD FieldData 1
yPlus 1 3 float
3 20 50
"""

VTK_51 = """# vtk DataFile Version 5.1
sampleSurface
ASCII
DATASET POLYDATA
POINTS 8 double
0 0 0 1 0 0 1 1 0 0 1 0 2 0 0 2 1 0 4 0 0 4 1 0
POLYGONS 4 12
OFFSETS vtktypeint64
0 4 8 12
CONNECTIVITY vtktypeint64
0 1 2 3 1 4 5 2 4 6 7 5
CELL_DATA 3
SCALARS yPlus float 1
LOOKUP_TABLE default
3 20 50
"""

HEADER = "# Time\tpatch\tmin\tmax\taverage\n"


def write_yplus(root: Path, time: str, rows: list[tuple[str, float, float, float]]) -> None:
    d = root / "postProcessing" / "yPlus" / time
    d.mkdir(parents=True, exist_ok=True)
    body = "".join(f"{time}\t{p}\t{lo}\t{hi}\t{avg}\n" for p, lo, hi, avg in rows)
    (d / "yPlus.dat").write_text(HEADER + body, encoding="utf-8")


class TestYplusDistribution(unittest.TestCase):
    """From-zero plan §3.4: each run reports its area-weighted y+ and the 5-30 share."""

    def test_reads_both_vtk_layouts(self):
        with tempfile.TemporaryDirectory() as tmp:
            for text in (VTK_CLASSIC, VTK_V2606, VTK_51):
                path = Path(tmp) / "walls.vtk"
                path.write_text(text, encoding="utf-8")
                areas, values = read_vtk_polydata(path)
                self.assertEqual([round(a, 9) for a in areas], [1.0, 1.0, 2.0])
                self.assertEqual(values, [3.0, 20.0, 50.0])

    def test_area_weighted_bands_and_percentiles(self):
        dist = yplus_distribution([1.0, 1.0, 2.0], [3.0, 20.0, 50.0])
        self.assertEqual(dist["bands"], {"0-5": 0.25, "5-30": 0.25, "30-300": 0.5, "300+": 0.0})
        self.assertEqual(dist["buffer_fraction"], 0.25)
        self.assertEqual(dist["above_100_fraction"], 0.0)
        # Phase 1 §3.4: area-weighted share with realised y+ > 100 (boundary value 100 excluded).
        high = yplus_distribution([1.0, 1.0, 2.0], [3.0, 100.0, 150.0])
        self.assertEqual(high["above_100_fraction"], 0.5)
        self.assertAlmostEqual(dist["mean"], (3 + 20 + 100) / 4, places=2)
        self.assertEqual(dist["percentiles"]["p50"], 20.0)
        self.assertEqual(dist["percentiles"]["p95"], 50.0)
        self.assertFalse(yplus_distribution([], [])["available"])

    def test_case_reader_uses_the_newest_sample(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(read_yplus_distribution(tmp)["available"])
            for time, text in (("400", VTK_CLASSIC.replace("3 20 50", "1 1 1")), ("800", VTK_CLASSIC)):
                d = Path(tmp) / "postProcessing" / "yPlusSurfaces" / time
                d.mkdir(parents=True)
                (d / "walls.vtk").write_text(text, encoding="utf-8")
            dist = read_yplus_distribution(tmp)
            self.assertTrue(dist["available"])
            self.assertEqual(dist["time"], 800.0)
            self.assertEqual(dist["buffer_fraction"], 0.25)
            self.assertEqual(dist["above_100_fraction"], 0.0)

    def test_unreadable_sample_is_reported_not_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "postProcessing" / "yPlusSurfaces" / "800"
            d.mkdir(parents=True)
            (d / "walls.vtk").write_text("binary junk", encoding="utf-8")
            dist = read_yplus_distribution(tmp)
            self.assertFalse(dist["available"])
            self.assertIn("unreadable", dist["note"])


class TestFindYplusFiles(unittest.TestCase):
    def test_finds_and_orders_time_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_yplus(root, "100", [("body", 40, 60, 50)])
            write_yplus(root, "200", [("body", 40, 60, 50)])
            files = find_yplus_files(root)
            self.assertEqual([f.parent.name for f in files], ["100", "200"])

    def test_falls_back_to_processor_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_yplus(root / "processor0", "100", [("body", 40, 60, 50)])
            files = find_yplus_files(root)
            self.assertTrue(files)

    def test_empty_when_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(find_yplus_files(Path(tmp)), [])


class TestReadYplus(unittest.TestCase):
    def test_reads_patches(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_yplus(root, "100", [("body", 1.0, 5.0, 3.0), ("ground", 0.5, 2.0, 1.2)])
            data = read_yplus(find_yplus_files(root))
            self.assertAlmostEqual(data["body"]["average"], 3.0)
            self.assertAlmostEqual(data["ground"]["min"], 0.5)

    def test_later_time_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_yplus(root, "100", [("body", 1.0, 5.0, 3.0)])
            write_yplus(root, "200", [("body", 10.0, 20.0, 15.0)])
            data = read_yplus(find_yplus_files(root))
            self.assertAlmostEqual(data["body"]["average"], 15.0)

    def test_malformed_rows_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d = root / "postProcessing" / "yPlus" / "100"
            d.mkdir(parents=True)
            (d / "yPlus.dat").write_text(
                HEADER + "100\tbody\tnot\ta\tnumber\n200\tbody\t1\t2\t1.5\n", encoding="utf-8"
            )
            data = read_yplus(find_yplus_files(root))
            self.assertIn("body", data)
            self.assertAlmostEqual(data["body"]["average"], 1.5)


class TestCheckYplusTarget(unittest.TestCase):
    def _data(self, avg, patch="body"):
        return {patch: {"min": avg * 0.5, "max": avg * 2, "average": avg, "time": 100.0}}

    def test_on_target(self):
        res = check_yplus_target(self._data(40.0), target=40.0)
        self.assertEqual(res["patches"]["body"]["status"], "on_target")
        self.assertEqual(res["off_target"], [])

    def test_nan_average_is_not_reported_as_met(self):
        nan = float("nan")
        res = check_yplus_target(self._data(nan), target=40.0)
        self.assertNotIn("met", res["note"])
        self.assertIn("no valid average y+ on body", res["note"])
        res = check_yplus_target({**self._data(40.0), **self._data(nan, "wing")}, target=40.0)
        self.assertIn("met on 1 of 2 patch(es); no valid average y+ on wing", res["note"])

    def test_acceptable_wall_function_tier(self):
        res = check_yplus_target(self._data(120.0), target=40.0)
        self.assertEqual(res["patches"]["body"]["status"], "acceptable")
        self.assertEqual(res["off_target"], [])

    def test_wall_resolved_target_rejects_high_yplus(self):
        # A y+ 1 target realised at 250 is off-target, not acceptable.
        res = check_yplus_target(self._data(250.0), target=1.0)
        self.assertEqual(res["patches"]["body"]["status"], "off_target")
        self.assertIn("body", res["off_target"])

    def test_wall_resolved_target_accepts_low_yplus(self):
        res = check_yplus_target(self._data(3.0), target=1.0)
        self.assertEqual(res["patches"]["body"]["status"], "acceptable")

    def test_off_target(self):
        res = check_yplus_target(self._data(500.0), target=40.0)
        self.assertEqual(res["patches"]["body"]["status"], "off_target")
        self.assertIn("body", res["off_target"])
        self.assertIn("missed", res["note"])

    def test_unavailable_without_data(self):
        self.assertFalse(check_yplus_target({}, target=40.0)["available"])

    def test_no_target_lists_values(self):
        res = check_yplus_target(self._data(40.0), target=None)
        self.assertTrue(res["available"])
        self.assertIsNone(res["target"])
        self.assertEqual(res["patches"]["body"]["status"], "on_target")

    def test_zero_target_treated_as_none(self):
        res = check_yplus_target(self._data(40.0), target=0.0)
        self.assertIsNone(res["target"])


if __name__ == "__main__":
    unittest.main()
