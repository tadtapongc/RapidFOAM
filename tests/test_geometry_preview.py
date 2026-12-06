"""Display copies of large STLs (geometry/preview.py)."""
from __future__ import annotations

import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rapidfoam.geometry.preview import iter_triangles, write_preview_stl  # noqa: E402
from rapidfoam.geometry.stl import write_stl  # noqa: E402


def plate(n: int, size: float = 1.0):
    """A flat n x n plate in the x-z plane, two triangles per square."""
    h = size / n
    tris = []
    for i in range(n):
        for j in range(n):
            a = (i * h, 0.0, j * h)
            b = ((i + 1) * h, 0.0, j * h)
            c = ((i + 1) * h, 0.0, (j + 1) * h)
            d = (i * h, 0.0, (j + 1) * h)
            tris.append(((0.0, 1.0, 0.0), a, b, c))
            tris.append(((0.0, 1.0, 0.0), a, c, d))
    return tris


def read_binary(path: Path):
    data = path.read_bytes()
    n = struct.unpack_from("<I", data, 80)[0]
    assert len(data) == 84 + 50 * n
    return n, [struct.unpack_from("<12f", data, 84 + 50 * k) for k in range(n)]


class PreviewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_fine_plate_is_reduced_and_keeps_its_extent(self):
        src = self.tmp / "plate.stl"
        write_stl(src, "plate", plate(200))  # 80 000 triangles
        info = write_preview_stl(src, self.tmp / "preview.stl", cells_across=20)
        self.assertEqual(info["triangles_in"], 80_000)
        n, tris = read_binary(self.tmp / "preview.stl")
        self.assertEqual(n, info["triangles_out"])
        self.assertLess(n, 2_000)
        self.assertGreater(n, 200)
        xs = [t[k] for t in tris for k in (3, 6, 9)]
        zs = [t[k] for t in tris for k in (5, 8, 11)]
        # Cluster centroids stay inside the original and cover most of it.
        self.assertGreaterEqual(min(xs), 0.0)
        self.assertLessEqual(max(xs), 1.0)
        self.assertGreater(max(xs) - min(xs), 0.9)
        self.assertGreater(max(zs) - min(zs), 0.9)
        for t in tris:  # normals are unit length and point along the plate normal
            self.assertAlmostEqual(abs(t[1]), 1.0, places=5)

    def test_binary_input_matches_ascii_input(self):
        tris = plate(40)
        ascii_src = self.tmp / "a.stl"
        write_stl(ascii_src, "a", tris)
        binary_src = self.tmp / "b.stl"
        with open(binary_src, "wb") as f:
            f.write(b"binary".ljust(80, b" "))
            f.write(struct.pack("<I", len(tris)))
            for nrm, v1, v2, v3 in tris:
                f.write(struct.pack("<12f2x", *nrm, *v1, *v2, *v3))
        self.assertEqual(len(list(iter_triangles(binary_src))), len(tris))
        a = write_preview_stl(ascii_src, self.tmp / "pa.stl", cells_across=10)
        b = write_preview_stl(binary_src, self.tmp / "pb.stl", cells_across=10)
        self.assertEqual(a["triangles_out"], b["triangles_out"])

    def test_empty_stl_is_rejected(self):
        src = self.tmp / "empty.stl"
        src.write_text("solid empty\nendsolid empty\n")
        with self.assertRaises(ValueError):
            write_preview_stl(src, self.tmp / "p.stl")


if __name__ == "__main__":
    unittest.main()
