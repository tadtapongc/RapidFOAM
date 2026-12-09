"""Fidelity-preset coverage regression tests.

Pins PAIN_POINTS.md #9c: the shipped ``configs/config.json`` used to write
concrete ``slurm.time`` / ``slurm.mem_per_cpu`` values, silently defeating the
fidelity-preset SLURM time/memory in ``run.sh``. The shipped config now omits
them and the generator resolves both with the same ``user_set`` guard.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rapidfoam.cli import _do_generate
from rapidfoam.geometry.stl import write_stl

REPO_ROOT = Path(__file__).resolve().parents[1]


class PresetCoverageTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        write_stl(self.root / "stl" / "body.stl", "body", [
            ((0, 0, 1), (0, 0, 0), (1, 0, 0), (0, 1, 3)),
        ])

    def _generate(self, cfg: dict) -> Path:
        path = self.root / "config.json"
        path.write_text(json.dumps(cfg), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            _do_generate(path, self.root)
        return self.root / "cases" / cfg["case_name"]

    def test_minimal_config_uses_preset_slurm(self):
        case = self._generate({
            "case_name": "preset_min",
            "stl_files": ["body.stl"],
            "fidelity": "fast",
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
        })
        run_sh = (case / "run.sh").read_text(encoding="utf-8")
        self.assertIn("--time=04:00:00", run_sh)

    def test_shipped_config_still_uses_preset_slurm(self):
        shipped = json.loads((REPO_ROOT / "configs" / "config.json").read_text(encoding="utf-8"))
        shipped.update({
            "case_name": "preset_shipped",
            "stl_files": ["body.stl"],
            "fidelity": "fine",
        })
        case = self._generate(shipped)
        run_sh = (case / "run.sh").read_text(encoding="utf-8")
        self.assertIn("--time=14:00:00", run_sh)
        self.assertIn("--mem-per-cpu=4G", run_sh)


def _quality_value(dict_text: str, key: str) -> list[str]:
    """Every value written for ``key`` in a snappyHexMeshDict (main gate and its relaxed block)."""
    values = []
    for line in dict_text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == key:
            values.append(parts[1].rstrip(";"))
    return values


class FineLayerGateTest(unittest.TestCase):
    """The fine (y+ ~ 1) preset relaxes the layer-pass checks that reject thin prisms."""

    setUp = PresetCoverageTest.setUp
    _generate = PresetCoverageTest._generate

    def _case(self, fidelity: str, **extra) -> Path:
        cfg = {
            "case_name": f"layer_gate_{fidelity}",
            "stl_files": ["body.stl"],
            "fidelity": fidelity,
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
        }
        cfg.update(extra)
        return self._generate(cfg)

    def test_fine_relaxes_only_the_layer_pass(self):
        case = self._case("fine")
        layering = (case / "system" / "snappyHexMeshDict_layering").read_text(encoding="utf-8")
        main = (case / "system" / "snappyHexMeshDict").read_text(encoding="utf-8")
        self.assertEqual(set(_quality_value(layering, "minDeterminant")), {"1e-06"})
        self.assertEqual(set(_quality_value(layering, "minVol")), {"1e-20"})
        self.assertEqual(set(_quality_value(layering, "minTetQuality")), {"-1e+30"})
        # The first meshing pass keeps the default gate.
        self.assertEqual(_quality_value(main, "minDeterminant")[0], "0.001")
        self.assertEqual(_quality_value(main, "minVol")[0], "1e-13")
        # Shape limits in the layer pass are untouched.
        self.assertEqual(set(_quality_value(layering, "maxNonOrtho")), {"65"})

    def test_standard_keeps_the_default_layer_gate(self):
        case = self._case("standard")
        layering = (case / "system" / "snappyHexMeshDict_layering").read_text(encoding="utf-8")
        self.assertEqual(set(_quality_value(layering, "minDeterminant")), {"0.001"})
        self.assertEqual(set(_quality_value(layering, "minVol")), {"1e-13"})

    def test_user_value_wins_over_the_fine_preset(self):
        case = self._case("fine", mesh_quality={"layering_relaxed": {"minDeterminant": 1e-4}})
        layering = (case / "system" / "snappyHexMeshDict_layering").read_text(encoding="utf-8")
        self.assertEqual(set(_quality_value(layering, "minDeterminant")), {"0.0001"})
        self.assertEqual(set(_quality_value(layering, "minVol")), {"1e-20"})


class FineVerdictBandTest(unittest.TestCase):
    """The fine preset grades aspect ratio for y+ ~ 1 stacks; other presets and bands are unchanged."""

    setUp = PresetCoverageTest.setUp
    _generate = PresetCoverageTest._generate
    _case = FineLayerGateTest._case

    def _bands(self, case: Path) -> dict:
        cfg = json.loads((case / "case_config.json").read_text(encoding="utf-8"))
        return cfg["mesh_quality"]["verdict_bands"]

    def test_fine_raises_only_the_aspect_ratio_band(self):
        bands = self._bands(self._case("fine"))
        self.assertEqual(bands["max_aspect_ratio"], {"good": 500.0, "caution": 1000.0})
        self.assertEqual(bands["min_determinant"], {"good": 0.05, "caution": 0.001})
        self.assertEqual(bands["max_non_ortho"], {"good": 60.0, "caution": 70.0})

    def test_standard_keeps_the_default_aspect_ratio_band(self):
        bands = self._bands(self._case("standard"))
        self.assertEqual(bands["max_aspect_ratio"], {"good": 50.0, "caution": 100.0})

    def test_user_bands_are_left_alone(self):
        case = self._case("fine", mesh_quality={"verdict_bands": {"max_aspect_ratio": {"good": 20, "caution": 40}}})
        self.assertEqual(self._bands(case)["max_aspect_ratio"], {"good": 20, "caution": 40})

    def test_fine_band_grades_a_y_plus_1_aspect_ratio_as_good(self):
        from rapidfoam.postproc.checkmesh import classify_value, resolve_bands

        fine = resolve_bands(self._bands(self._case("fine")))
        self.assertEqual(classify_value("max_aspect_ratio", 432.0, fine), "good")
        self.assertEqual(classify_value("max_aspect_ratio", 1500.0, fine), "marginal")
        self.assertEqual(classify_value("max_aspect_ratio", 432.0, resolve_bands(None)), "marginal")


if __name__ == "__main__":
    unittest.main()
