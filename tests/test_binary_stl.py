"""Binary STL input (stage 2, 2026-12-16): every reader accepts it and keeps case copies binary.

A binary STL holds one part and has no solid name, so its name is the file stem, the patch name
RapidFOAM uses anyway. ``copy_stl`` keeps binary inputs binary (replacing only the 80-byte header
with a non-"solid" label so SolidWorks headers never crash OpenFOAM v2606's STLReader), so a case
built from a binary export matches the ASCII twin identically outside ``constant/triSurface/``.
"""

from __future__ import annotations

import contextlib
import io
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rapidfoam.cli import _do_generate
from rapidfoam.geometry import stl as stl_mod
from rapidfoam.geometry.frontal import frontal_area, frontal_mask
from rapidfoam.geometry.preview import iter_triangles, write_preview_stl
from rapidfoam.geometry.stl import (
    copy_stl,
    is_binary_stl,
    read_stl,
    stl_analyze_full,
    stl_info,
    write_stl,
)


def _box(lo, hi):
    """12 outward-facing triangles of an axis-aligned box (coordinates exact in float32)."""
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    c = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
         (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    faces = [((0, 0, -1), (0, 3, 2, 1)), ((0, 0, 1), (4, 5, 6, 7)), ((0, -1, 0), (0, 1, 5, 4)),
             ((0, 1, 0), (3, 7, 6, 2)), ((-1, 0, 0), (0, 4, 7, 3)), ((1, 0, 0), (1, 2, 6, 5))]
    tris = []
    for n, (a, b, d, e) in faces:
        tris.append((n, c[a], c[b], c[d]))
        tris.append((n, c[a], c[d], c[e]))
    return [tuple(tuple(float(x) for x in v) for v in t) for t in tris]


def write_binary_stl(path: Path, triangles, header: bytes = b"binary test") -> None:
    with open(path, "wb") as f:
        f.write(header.ljust(80, b" ")[:80])
        f.write(struct.pack("<I", len(triangles)))
        for n, a, b, c in triangles:
            f.write(struct.pack("<12f2x", *n, *a, *b, *c))


# A car-like block on the ground plus a wing, all coordinates exact in float32.
BODY = _box((-0.25, 0.0, -1.0), (0.25, 0.375, 1.0))
WING = _box((-0.375, 0.0625, -1.25), (0.375, 0.125, -1.0625))


class BinaryReadersTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.ascii = self.tmp / "ascii" / "body.stl"
        self.binary = self.tmp / "binary" / "body.stl"
        write_stl(self.ascii, "body", BODY)
        self.binary.parent.mkdir()
        write_binary_stl(self.binary, BODY)

    def test_detection(self):
        self.assertFalse(is_binary_stl(self.ascii))
        self.assertTrue(is_binary_stl(self.binary))
        # SolidWorks writes "solid <name>" into the binary header: still binary.
        sw = self.tmp / "sw.stl"
        write_binary_stl(sw, BODY, header=b"solid body exported by CAD")
        self.assertTrue(is_binary_stl(sw))
        self.assertEqual(stl_info(sw), ("sw",) + stl_info(self.binary)[1:])

    def test_every_reader_matches_the_ascii_twin(self):
        self.assertEqual(stl_info(self.binary), stl_info(self.ascii))  # name: the stem, "body" in both
        a_name, a_n, a_box, a_edges, a_angles = stl_analyze_full(self.ascii)
        b_name, b_n, b_box, b_edges, b_angles = stl_analyze_full(self.binary)
        self.assertEqual((b_name, b_n, b_box), (a_name, a_n, a_box))
        self.assertEqual(b_edges, a_edges)
        self.assertEqual(b_angles, a_angles)
        self.assertGreater(a_angles.n_angles, 0)
        self.assertEqual(read_stl(self.binary), read_stl(self.ascii))
        self.assertEqual(list(iter_triangles(self.binary)), list(iter_triangles(self.ascii)))
        axes, window = (0, 1), (-1.0, 1.0, -1.0, 1.0)
        self.assertEqual(frontal_area([self.binary], axes, window), frontal_area([self.ascii], axes, window))

    def test_name_is_the_file_stem(self):
        other = self.tmp / "front_wing.stl"
        write_binary_stl(other, WING, header=b"solid SomethingElse")
        self.assertEqual(stl_info(other)[0], "front_wing")
        self.assertEqual(read_stl(other)[0], "front_wing")

    def test_case_copy_stays_binary_with_safe_header(self):
        # SolidWorks starts binary headers with "solid ..."; OpenFOAM v2606 misdetects that as
        # ASCII and segfaults in STLAsciiParseFlex::lex(). copy_stl must replace the 80-byte header
        # while streaming all triangle bytes verbatim.
        sw = self.tmp / "sw_body.stl"
        write_binary_stl(sw, BODY, header=b"solid WrongHeaderFromCAD")
        dst = self.tmp / "case" / "body.stl"
        n = copy_stl(sw, dst, "body")
        self.assertEqual(n, len(BODY))
        self.assertTrue(is_binary_stl(dst))
        raw = dst.read_bytes()
        self.assertFalse(raw[:80].lstrip().lower().startswith(b"solid"))
        self.assertIn(b"body", raw[:80])
        self.assertEqual(raw[80:], sw.read_bytes()[80:])
        self.assertEqual(read_stl(dst)[1], read_stl(self.ascii)[1])

        # In-place copy (src == dst) also works safely without truncating the source.
        self.assertEqual(copy_stl(sw, sw, "sw_body"), len(BODY))
        self.assertTrue(is_binary_stl(sw))
        self.assertFalse(sw.read_bytes()[:80].lstrip().lower().startswith(b"solid"))
        self.assertEqual(read_stl(sw)[1], read_stl(self.ascii)[1])

    def test_empty_binary_is_rejected(self):
        empty = self.tmp / "empty.stl"
        write_binary_stl(empty, [])
        for reader in (stl_info, stl_analyze_full, read_stl):
            with self.subTest(reader.__name__), self.assertRaises(ValueError):
                reader(empty)


class BinaryStudioTest(unittest.TestCase):
    """The Studio's library entry and display copy read a binary upload like its ASCII twin."""

    def test_library_entry_and_display_copy(self):
        from unittest.mock import patch

        from rapidfoam.web.routers import stl as stl_router

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "a").mkdir()
            (tmp / "b").mkdir()
            write_stl(tmp / "a" / "body.stl", "body", BODY)
            write_binary_stl(tmp / "b" / "body.stl", BODY, header=b"solid body")
            with patch.object(stl_router, "_PREVIEW_DIR", tmp / "previews"):
                entries = [stl_router._stl_entry(tmp / d / "body.stl") for d in ("a", "b")]
                previews = [stl_router._display_preview(tmp / d / "body.stl")[1] for d in ("a", "b")]
        self.assertEqual(entries[0].pop("format"), "ASCII STL")
        self.assertEqual(entries[1].pop("format"), "binary STL")
        entries[0].pop("size_bytes")
        entries[1].pop("size_bytes")
        self.assertEqual(entries[1], entries[0])
        self.assertNotIn("error", entries[1])
        self.assertEqual(previews[1], previews[0])


class BinaryGenerationTest(unittest.TestCase):
    """A case generated from binary STLs is the case generated from their ASCII twins."""

    CFG = {
        "case_name": "twin",
        "stl_files": ["body.stl", "wing.stl"],
        "fidelity": "fast",
        "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
        "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
        "symmetry_plane": 0.0,
        "domain": {"blockage": 0.005},
        "mesh_params": {"grading": "core", "auto_size": True, "auto_feature_angle": True,
                        "ground_gap": {"enabled": True, "parts": ["body"]}},
    }

    def _generate(self, root: Path, binary: bool) -> Path:
        (root / "stl").mkdir(parents=True)
        for stem, tris in (("body", BODY), ("wing", WING)):
            path = root / "stl" / f"{stem}.stl"
            if binary:
                write_binary_stl(path, tris, header=b"solid " + stem.encode())
            else:
                write_stl(path, stem, tris)
        cfg_path = root / "config.json"
        cfg_path.write_text(json.dumps(self.CFG), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            _do_generate(cfg_path, root)
        return root / "cases" / "twin"

    def test_same_case_from_binary_and_ascii(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            case_a = self._generate(Path(a), binary=False)
            case_b = self._generate(Path(b), binary=True)
            files_a = sorted(p.relative_to(case_a) for p in case_a.rglob("*") if p.is_file())
            files_b = sorted(p.relative_to(case_b) for p in case_b.rglob("*") if p.is_file())
            self.assertEqual(files_a, files_b)
            stl_copies = {Path("constant/triSurface/body.stl"), Path("constant/triSurface/wing.stl")}
            self.assertTrue(stl_copies <= set(files_a))
            for rel in files_a:
                with self.subTest(str(rel)):
                    if rel in stl_copies:
                        # Binary input stays binary with a safe non-"solid" header (OpenFOAM v2606).
                        self.assertTrue(is_binary_stl(case_b / rel))
                        self.assertFalse((case_b / rel).read_bytes()[:80].lstrip().lower().startswith(b"solid"))
                        self.assertEqual(read_stl(case_b / rel), read_stl(case_a / rel))
                    else:
                        self.assertEqual((case_b / rel).read_bytes(), (case_a / rel).read_bytes())


@unittest.skipIf(stl_mod._np is None, "numpy not installed")
class BinaryNumpyFastPathTest(unittest.TestCase):
    """Optional NumPy binary fast-paths match the pure-Python fallback across chunk boundaries."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def _plate_binary(self, name: str, n: int = 30) -> Path:
        h = 1.0 / n
        tris = []
        for i in range(n):
            for j in range(n):
                a = (i * h, 0.0, j * h)
                b = ((i + 1) * h, 0.0, j * h)
                c = ((i + 1) * h, 0.0, (j + 1) * h)
                d = (i * h, 0.0, (j + 1) * h)
                tris.append(((0.0, 1.0, 0.0), a, b, c))
                tris.append(((0.0, 1.0, 0.0), a, c, d))
        path = self.tmp / name
        write_binary_stl(path, tris)
        return path

    def test_stl_info_matches_python_across_chunks_and_nan(self):
        from unittest.mock import patch

        path = self._plate_binary("plate.stl", n=15)  # 450 triangles
        with patch.object(stl_mod, "_NP_CHUNK_TRIANGLES", 70):
            np_info = stl_info(path)
        with patch.object(stl_mod, "_np", None):
            py_info = stl_info(path)
        self.assertEqual(np_info, py_info)

        # NaN coordinate falls back cleanly to pure Python instead of returning NaN bounds.
        nan_stl = self.tmp / "nan.stl"
        tris = list(BODY) + [((0.0, 0.0, 1.0), (float("nan"), 0.0, 0.0), (0.1, 0.0, 0.0), (0.0, 0.1, 0.0))]
        write_binary_stl(nan_stl, tris)
        with patch.object(stl_mod, "_np", None):
            py_nan = stl_info(nan_stl)
        self.assertEqual(stl_info(nan_stl), py_nan)

    def test_preview_matches_python_across_chunks_and_edge_cases(self):
        from unittest.mock import patch

        path = self._plate_binary("mesh.stl", n=24)  # 1,152 triangles
        dst_np = self.tmp / "prev_np.stl"
        dst_py = self.tmp / "prev_py.stl"
        with patch.object(stl_mod, "_NP_CHUNK_TRIANGLES", 130):
            info_np = write_preview_stl(path, dst_np, cells_across=12)
        with patch.object(stl_mod, "_np", None):
            info_py = write_preview_stl(path, dst_py, cells_across=12)

        self.assertEqual(info_np, info_py)
        tris_np = read_stl(dst_np)[1]
        tris_py = read_stl(dst_py)[1]
        self.assertEqual(len(tris_np), len(tris_py))
        for t_np, t_py in zip(tris_np, tris_py):
            for v_np, v_py in zip(t_np, t_py):
                for a, b in zip(v_np, v_py):
                    self.assertAlmostEqual(a, b, places=5)

        # Out-of-range caller bounds fall back cleanly to pure Python.
        dst_oob = self.tmp / "oob.stl"
        dst_oob_py = self.tmp / "oob_py.stl"
        tight_bounds = ((0.5, 0.0, 0.5), (1.0, 0.0, 1.0))
        info_oob = write_preview_stl(path, dst_oob, cells_across=10, bounds=tight_bounds)
        with patch.object(stl_mod, "_np", None):
            info_oob_py = write_preview_stl(path, dst_oob_py, cells_across=10, bounds=tight_bounds)
        self.assertEqual(info_oob, info_oob_py)

        # All triangles collapsing into one cell produces an empty binary preview cleanly.
        tiny = self.tmp / "tiny.stl"
        write_binary_stl(tiny, [((0.0, 0.0, 1.0), (0.0, 0.0, 0.0), (1e-6, 0.0, 0.0), (0.0, 1e-6, 0.0))])
        dst_empty = self.tmp / "empty_prev.stl"
        res = write_preview_stl(tiny, dst_empty, cells_across=10, bounds=((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)))
        self.assertEqual(res["triangles_out"], 0)
        self.assertEqual(dst_empty.stat().st_size, 84)

    def test_frontal_mask_is_pixel_identical_across_sizes_and_ties(self):
        import random
        from unittest.mock import patch

        rnd = random.Random(20261216)
        tris = []
        # Mix 1x1, 2x2..4x4, large, out-of-window, degenerate, and exact half/quarter pixel ties.
        for _ in range(1200):
            span = rnd.choice((0.0004, 0.002, 0.01, 0.05, 0.35))
            cx, cy = rnd.uniform(-0.1, 1.1), rnd.uniform(-0.1, 0.9)
            verts = tuple((cx + rnd.uniform(-span, span), cy + rnd.uniform(-span, span), 0.0) for _ in range(3))
            tris.append(((0.0, 0.0, 1.0), *verts))
        grid = [k / 160.0 for k in range(-4, 165)]
        for _ in range(800):
            verts = tuple((rnd.choice(grid), rnd.choice(grid[:125]), 0.0) for _ in range(3))
            tris.append(((0.0, 0.0, 1.0), *verts))
        # Edge-on triangle (det == 0).
        tris.append(((0.0, 0.0, 1.0), (0.1, 0.2, 0.0), (0.5, 0.2, 0.0), (0.9, 0.2, 0.0)))

        stl_path = self.tmp / "rand.stl"
        write_binary_stl(stl_path, tris)
        window = (0.0, 1.0, 0.0, 0.75)

        with patch.object(stl_mod, "_NP_CHUNK_TRIANGLES", 300):
            mask_np, h_np = frontal_mask([stl_path], (0, 1), window, pixels_across=120)
        with patch.object(stl_mod, "_np", None):
            mask_py, h_py = frontal_mask([stl_path], (0, 1), window, pixels_across=120)

        self.assertEqual(h_np, h_py)
        self.assertEqual(mask_np, mask_py)
        self.assertGreater(mask_np.count(1), 0)

        # Mixed binary + ASCII paths in one call match pure Python too.
        ascii_wing = self.tmp / "wing.stl"
        write_stl(ascii_wing, "wing", WING)
        bin_body = self.tmp / "body.stl"
        write_binary_stl(bin_body, BODY)
        mix_window = (-0.5, 0.5, 0.0, 0.5)
        area_np = frontal_area([bin_body, ascii_wing], (0, 1), mix_window, pixels_across=200)
        with patch.object(stl_mod, "_np", None):
            area_py = frontal_area([bin_body, ascii_wing], (0, 1), mix_window, pixels_across=200)
        self.assertEqual(area_np, area_py)


if __name__ == "__main__":
    unittest.main()
