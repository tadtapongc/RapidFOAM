"""Unit tests for y+-driven boundary-layer sizing."""

import math
import tempfile
import unittest
from pathlib import Path

from rapidfoam.config import DEFAULT_CONFIG, deep_merge
from rapidfoam.meshing.layers import (
    estimate_friction_velocity,
    first_layer_height,
    resolve_layers,
)
from rapidfoam.meshing.params import compute_mesh_params
from rapidfoam.meshing.pipeline import emit_mesh_files_from_config
from rapidfoam.meshing.presets import FIDELITY_PRESETS

BOUNDS = ((-0.745, 0.0, -2.961), (0.745, 1.145, 0.296))
NU = 1.516e-5
U = 16.67


def base_cfg(preset="standard"):
    p = FIDELITY_PRESETS[preset]
    length = BOUNDS[1][2] - BOUNDS[0][2]
    return {
        "flow": {"velocity": U, "direction": "-z", "ground_mode": "moving"},
        "outputs": {"downforce_axis": "-y"},
        "fluid": {"nu": NU, "rho": 1.225},
        "mesh_params": {
            "base_cell_size": length / p["cells_per_length"],
            "surface_level": list(p["surface_level"]),
        },
        "layers": {
            "n_layers": p["n_layers"],
            "expansion_ratio": p["expansion_ratio"],
            "y_plus_target": p["y_plus_target"],
        },
        "fidelity": preset,
    }


def full_cfg(preset="standard", **overrides):
    cfg = deep_merge(DEFAULT_CONFIG, base_cfg(preset))
    cfg.update(overrides)
    return cfg


class TestFrictionVelocity(unittest.TestCase):
    def test_turbulent_branch_matches_correlation(self):
        length = 3.257
        Re = U * length / NU
        self.assertGreater(Re, 5.0e5)
        expected = U * math.sqrt(0.5 * 0.026 * Re ** (-1.0 / 7.0))
        self.assertAlmostEqual(estimate_friction_velocity(U, NU, length), expected)

    def test_laminar_branch_matches_blasius(self):
        velocity, length = 1.0, 0.05
        Re = velocity * length / NU
        self.assertLess(Re, 5.0e5)
        expected = velocity * math.sqrt(0.5 * 1.328 / math.sqrt(Re))
        self.assertAlmostEqual(estimate_friction_velocity(velocity, NU, length), expected)

    def test_monotonic_in_velocity_and_length(self):
        base = estimate_friction_velocity(10.0, NU, 1.0)
        self.assertGreater(estimate_friction_velocity(20.0, NU, 1.0), base)
        # A longer plate lowers Cf, so u_tau decreases for fixed velocity
        self.assertLess(estimate_friction_velocity(10.0, NU, 2.0), base)

    def test_invalid_inputs_return_zero(self):
        self.assertEqual(estimate_friction_velocity(0.0, NU, 1.0), 0.0)
        self.assertEqual(estimate_friction_velocity(U, 0.0, 1.0), 0.0)


class TestFirstLayerHeight(unittest.TestCase):
    def test_formula_uses_cell_centre_convention(self):
        u_tau = 0.65
        self.assertAlmostEqual(first_layer_height(40, u_tau, NU), 2.0 * 40 * NU / u_tau)

    def test_invalid_u_tau_returns_zero(self):
        self.assertEqual(first_layer_height(40, 0.0, NU), 0.0)


class TestResolveLayers(unittest.TestCase):
    def test_preset_target_resolves_to_absolute(self):
        cfg = base_cfg("standard")
        res = resolve_layers(cfg, BOUNDS)
        layers = cfg["layers"]
        self.assertFalse(layers["relativeSizes"])
        self.assertAlmostEqual(layers["first_layer_thickness"], res["first_layer_thickness"])
        # min_thickness equals the full first layer (snappy drops whole stacks
        # rather than extrude degenerate ones).
        self.assertAlmostEqual(layers.get("min_thickness"), layers["first_layer_thickness"])
        self.assertGreater(res["u_tau"], 0.0)
        self.assertIsNotNone(res["y_plus_effective"])
        self.assertIsNotNone(res["stack"])
        self.assertIn("_resolved", layers)

    def test_clamp_uses_finest_surface_cell_to_preserve_coverage(self):
        # The ceiling uses level1 (the finest surface cell) so a layer thick
        # enough for snappy to drop is never requested in the first place; this
        # keeps boundary-layer coverage high (a measured regression showed the
        # thicker level0 ceiling collapsed coverage ~91% -> ~20%).
        cfg = base_cfg("standard")
        cfg["layers"]["y_plus_target"] = 40  # needs ~1.87 mm; finest cell allows ~0.41 mm
        res = resolve_layers(cfg, BOUNDS)
        level1 = cfg["mesh_params"]["surface_level"][1]
        cell_fine = cfg["mesh_params"]["base_cell_size"] / 2 ** level1
        self.assertLessEqual(cfg["layers"]["first_layer_thickness"], 0.5 * cell_fine + 1e-12)
        # A high target is unreachable at this surface resolution, so it IS clamped.
        self.assertTrue(res["clamped"])
        self.assertLess(res["y_plus_effective"], res["y_plus_target"])
        # Provenance for the CLI warning is populated.
        self.assertEqual(res["clamp_level"], level1)
        self.assertIsNotNone(res["clamp_cell_m"])
        self.assertIsNotNone(res["requested_thickness"])
        self.assertIsNotNone(res["thickness_max"])

    def test_low_target_fits_under_finest_cell(self):
        # A tiny first layer fits easily, so no clamp and y+ meets the target.
        cfg = base_cfg("standard")
        cfg["layers"]["y_plus_target"] = 5
        res = resolve_layers(cfg, BOUNDS)
        self.assertFalse(res["clamped"])
        self.assertEqual(res["clamp_level"], cfg["mesh_params"]["surface_level"][1])
        self.assertAlmostEqual(res["y_plus_effective"], 5.0, delta=0.5)

    def test_explicit_first_layer_wins(self):
        cfg = base_cfg("standard")
        cfg["layers"].update(relativeSizes=False, first_layer_thickness=2e-5)
        res = resolve_layers(cfg, BOUNDS, explicit_first_layer=True)
        self.assertEqual(cfg["layers"]["first_layer_thickness"], 2e-5)
        # min_thickness derives from the first layer (default ratio 1.0) unless
        # explicitly set.
        self.assertAlmostEqual(cfg["layers"]["min_thickness"], 2e-5)
        self.assertAlmostEqual(res["y_plus_effective"], 2e-5 * res["u_tau"] / (2.0 * NU))

    def test_explicit_min_thickness_wins_with_explicit_first_layer(self):
        cfg = base_cfg("standard")
        cfg["layers"].update(relativeSizes=False, first_layer_thickness=2e-5, min_thickness=2e-5)
        resolve_layers(cfg, BOUNDS, explicit_first_layer=True, explicit_min_thickness=True)
        self.assertEqual(cfg["layers"]["min_thickness"], 2e-5)

    def test_no_target_is_noop(self):
        cfg = base_cfg("standard")
        cfg["layers"].pop("y_plus_target")
        cfg["layers"].update(relativeSizes=True, first_layer_thickness=0.3, min_thickness=0.05)
        res = resolve_layers(cfg, BOUNDS)
        self.assertEqual(cfg["layers"]["first_layer_thickness"], 0.3)
        self.assertTrue(cfg["layers"]["relativeSizes"])
        self.assertIsNone(res["first_layer_thickness"])

    def test_invalid_target_ignored(self):
        cfg = base_cfg("standard")
        cfg["layers"]["y_plus_target"] = "bogus"
        res = resolve_layers(cfg, BOUNDS)
        self.assertIsNone(res["first_layer_thickness"])

    def test_min_thickness_equals_first_layer(self):
        cfg = base_cfg("standard")
        resolve_layers(cfg, BOUNDS)
        layers = cfg["layers"]
        self.assertAlmostEqual(layers["min_thickness"], layers["first_layer_thickness"])

    def test_min_thickness_ratio_scales_the_floor(self):
        cfg = base_cfg("standard")
        cfg["layers"]["min_thickness_ratio"] = 0.5
        resolve_layers(cfg, BOUNDS)
        layers = cfg["layers"]
        self.assertAlmostEqual(layers["min_thickness"], 0.5 * layers["first_layer_thickness"])

    def test_min_thickness_ratio_ignored_when_explicit_min(self):
        cfg = base_cfg("standard")
        cfg["layers"]["min_thickness_ratio"] = 0.5
        cfg["layers"]["min_thickness"] = 9e-5
        resolve_layers(cfg, BOUNDS, explicit_min_thickness=True)
        self.assertEqual(cfg["layers"]["min_thickness"], 9e-5)

    def test_explicit_min_thickness_still_wins(self):
        cfg = base_cfg("standard")
        cfg["layers"]["min_thickness"] = 9e-5
        resolve_layers(cfg, BOUNDS, explicit_min_thickness=True)
        self.assertEqual(cfg["layers"]["min_thickness"], 9e-5)

    def test_fine_preset_reaches_low_y_plus(self):
        cfg = base_cfg("fine")
        res = resolve_layers(cfg, BOUNDS)
        self.assertFalse(cfg["layers"]["relativeSizes"])
        self.assertIsNotNone(res["y_plus_effective"])
        self.assertLess(res["y_plus_effective"], 2.0)


class TestPresetSchema(unittest.TestCase):
    def test_all_presets_carry_fsae_fields(self):
        for name, p in FIDELITY_PRESETS.items():
            with self.subTest(preset=name):
                self.assertIsNotNone(p.get("y_plus_target"))
                self.assertIsNotNone(p.get("cells_per_length"))
                self.assertIsInstance(p.get("ground_layers"), bool)
                self.assertTrue(p.get("distance_shells"))
                self.assertIn("slurm_mem_per_cpu", p)

    def test_y_plus_tiers_are_ordered(self):
        # Wall-function tiers (fast, standard) stay at or above 30; fine stays the low-y+ tier.
        fast = FIDELITY_PRESETS["fast"]["y_plus_target"]
        std = FIDELITY_PRESETS["standard"]["y_plus_target"]
        fine = FIDELITY_PRESETS["fine"]["y_plus_target"]
        self.assertGreaterEqual(fast, std)
        self.assertGreater(std, fine)
        self.assertLessEqual(fine, 5)
        for name, preset in FIDELITY_PRESETS.items():
            with self.subTest(preset=name):
                self.assertFalse(preset["ground_layers"])

    def test_fine_uses_budget_friendly_tangential_levels(self):
        self.assertLessEqual(FIDELITY_PRESETS["fine"]["maxGlobalCells"], 32_000_000)
        self.assertGreaterEqual(FIDELITY_PRESETS["fine"]["n_layers"], 10)


class TestMeshParamsScaling(unittest.TestCase):
    def test_auto_base_cell_scales_with_model_length(self):
        cfg = full_cfg("standard")
        cfg["mesh_params"] = {}
        small = compute_mesh_params(cfg, ((-0.2, 0.0, -0.3), (0.2, 0.6, 0.3)))
        large = compute_mesh_params(cfg, BOUNDS)
        self.assertAlmostEqual(small["base_cell_size"], round(0.6 / 30, 4), places=4)
        self.assertAlmostEqual(large["base_cell_size"], round(3.257 / 30, 4), places=4)
        self.assertLess(small["base_cell_size"], large["base_cell_size"])

    def test_shells_are_base_cell_multiples(self):
        cfg = full_cfg("standard")
        cfg["mesh_params"] = {}
        params = compute_mesh_params(cfg, BOUNDS)
        raw_base = 3.257 / 30.0
        self.assertEqual(
            [d for d, _ in params["distance_levels"]],
            [round(0.25 * raw_base, 6), round(0.8 * raw_base, 6)],
        )

    def test_explicit_base_cell_wins(self):
        cfg = full_cfg("standard")
        params = compute_mesh_params(cfg, BOUNDS)
        self.assertAlmostEqual(params["base_cell_size"], cfg["mesh_params"]["base_cell_size"], places=4)


class TestGroundLayerEmission(unittest.TestCase):
    def _dict_text(self, ground, ground_n=None):
        cfg = deep_merge(DEFAULT_CONFIG, {
            "stl_files": ["body.stl"],
            "flow": {"velocity": U, "direction": "-z", "ground_mode": "moving"},
        })
        cfg["stl_names"] = ["body"]
        cfg["domain_box"] = {"min": [0.0, 0.0, -2.0], "max": [4.0, 3.0, 6.0]}
        cfg["layers"] = dict(
            cfg["layers"],
            ground_layers=ground,
            y_plus_target=40,
            n_layers=3,
            expansion_ratio=1.2,
        )
        if ground_n is not None:
            cfg["layers"]["ground_n_layers"] = ground_n
        cfg["mesh_params"] = compute_mesh_params(cfg, ((-0.5, 0.0, -1.5), (0.5, 1.0, 1.5)))
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "system").mkdir()
            emit_mesh_files_from_config(cfg, case)
            return (case / "system" / "snappyHexMeshDict").read_text(encoding="utf-8")

    def test_ground_layers_capped_by_default(self):
        text = self._dict_text(True)
        self.assertIn('"ground" { nSurfaceLayers 2; }', text)
        self.assertIn('"body" { nSurfaceLayers 3; }', text)

    def test_ground_n_layers_override(self):
        self.assertIn('"ground" { nSurfaceLayers 1; }', self._dict_text(True, ground_n=1))

    def test_ground_layers_absent_when_disabled(self):
        self.assertNotIn('"ground" { nSurfaceLayers', self._dict_text(False))


class TestTwoPassLayering(unittest.TestCase):
    def _write(self, two_pass):
        cfg = deep_merge(DEFAULT_CONFIG, {
            "stl_files": ["body.stl"],
            "flow": {"velocity": U, "direction": "-z", "ground_mode": "moving"},
        })
        cfg["stl_names"] = ["body"]
        cfg["domain_box"] = {"min": [0.0, 0.0, -2.0], "max": [4.0, 3.0, 6.0]}
        cfg["layers"] = dict(cfg["layers"], two_pass=two_pass, y_plus_target=40, n_layers=3)
        cfg["mesh_params"] = compute_mesh_params(cfg, ((-0.5, 0.0, -1.5), (0.5, 1.0, 1.5)))
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "system").mkdir()
            emit_mesh_files_from_config(cfg, case)
            normal = (case / "system" / "snappyHexMeshDict").read_text(encoding="utf-8")
            layering = case / "system" / "snappyHexMeshDict_layering"
            lay_text = layering.read_text(encoding="utf-8") if layering.exists() else None
            return normal, lay_text

    def test_disabled_is_single_pass(self):
        normal, lay = self._write(False)
        self.assertIsNone(lay)
        self.assertIn("addLayers       true;", normal)

    def test_enabled_writes_layering_dict(self):
        normal, lay = self._write(True)
        self.assertIsNotNone(lay)
        # Pass 1 only castellates + snaps; pass 2 adds the layers.
        self.assertIn("castellatedMesh true;", normal)
        self.assertIn("addLayers       false;", normal)
        self.assertIn("castellatedMesh false;", lay)
        self.assertIn("snap            false;", lay)
        self.assertIn("addLayers       true;", lay)
        # Layering pass uses the configured layering_relaxed limits (a bounded
        # relaxation of the main gate), not a total disable:
        # maxNonOrtho 65 / maxInternalSkewness 5.
        self.assertIn("maxNonOrtho         65;", lay)
        self.assertIn("maxInternalSkewness 5;", lay)
        self.assertNotIn("-1e30", lay)

    def test_layering_relaxed_override_is_honoured(self):
        cfg = deep_merge(DEFAULT_CONFIG, {
            "stl_files": ["body.stl"],
            "flow": {"velocity": U, "direction": "-z", "ground_mode": "moving"},
        })
        cfg["stl_names"] = ["body"]
        cfg["domain_box"] = {"min": [0.0, 0.0, -2.0], "max": [4.0, 3.0, 6.0]}
        cfg["layers"] = dict(cfg["layers"], two_pass=True, y_plus_target=40, n_layers=3)
        cfg["mesh_quality"] = dict(cfg["mesh_quality"], layering_relaxed={"maxNonOrtho": 90, "minDeterminant": 1e-6})
        cfg["mesh_params"] = compute_mesh_params(cfg, ((-0.5, 0.0, -1.5), (0.5, 1.0, 1.5)))
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "system").mkdir()
            emit_mesh_files_from_config(cfg, case)
            lay = (case / "system" / "snappyHexMeshDict_layering").read_text(encoding="utf-8")
        self.assertIn("maxNonOrtho         90;", lay)
        self.assertIn("minDeterminant      1e-06;", lay)
        # A key absent from the override still falls back to the strict controls.
        self.assertIn("minVol              1e-13;", lay)


class TestGroundLayerGuard(unittest.TestCase):
    def _cfg(self, ground_clearance=None, n_layers=3):
        cfg = full_cfg("standard")
        cfg["layers"] = dict(
            cfg["layers"],
            ground_layers=True,
            y_plus_target=40,
            n_layers=n_layers,
            expansion_ratio=1.2,
        )
        if ground_clearance is not None:
            cfg["ground_clearance"] = ground_clearance
        return cfg

    def test_touching_ground_disables_optin(self):
        cfg = self._cfg()
        res = resolve_layers(cfg, BOUNDS)
        self.assertFalse(cfg["layers"]["ground_layers"])
        self.assertFalse(res["ground_layers"])
        self.assertIn("clearance", res["ground_layers_note"])

    def test_clearance_keeps_optin_capped(self):
        cfg = self._cfg(ground_clearance=0.05)
        res = resolve_layers(cfg, BOUNDS)
        self.assertTrue(cfg["layers"]["ground_layers"])
        self.assertEqual(res["ground_n_layers"], 2)
        self.assertIn("capped", res["ground_layers_note"])

    def test_ground_n_layers_override_kept(self):
        cfg = self._cfg(ground_clearance=0.05)
        cfg["layers"]["ground_n_layers"] = 1
        res = resolve_layers(cfg, BOUNDS)
        self.assertTrue(cfg["layers"]["ground_layers"])
        self.assertEqual(res["ground_n_layers"], 1)

    def test_ground_layers_off_by_default_no_note(self):
        cfg = full_cfg("standard")
        cfg["layers"].pop("ground_layers", None)
        res = resolve_layers(cfg, BOUNDS)
        self.assertFalse(res["ground_layers"])
        self.assertEqual(res["ground_layers_note"], "")

    def test_ground_plane_clearance_is_measured_to_the_domain_floor(self):
        # Regression: the clearance was 10 mm (GROUND_EMBED) too large. The ground patch is the
        # domain floor, written at ground_plane itself.
        from rapidfoam.meshing.domain import compute_domain_box
        cfg = self._cfg()
        cfg.pop("ground_clearance", None)
        cfg["ground_plane"] = -0.02
        res = resolve_layers(cfg, BOUNDS)
        smin_up = BOUNDS[0][1]
        floor = compute_domain_box(deep_merge(DEFAULT_CONFIG, cfg), BOUNDS)["min"][1]
        self.assertAlmostEqual(floor, -0.02)
        self.assertAlmostEqual(res["ground_clearance"], smin_up - floor)


class TestYPlusFit(unittest.TestCase):
    """Opt-in layers.y_plus_fit: recalculate instead of clamping a y+ target."""

    def _cfg(self, target, fit=True):
        cfg = base_cfg("standard")
        cfg["layers"]["y_plus_target"] = target
        if fit:
            cfg["layers"]["y_plus_fit"] = fit
        return cfg

    def test_disabled_leaves_clamp_and_level_unchanged(self):
        cfg = self._cfg(40, fit=False)
        original_level = list(cfg["mesh_params"]["surface_level"])
        res = resolve_layers(cfg, BOUNDS)
        self.assertTrue(res["clamped"])
        self.assertFalse(res["fit_applied"])
        self.assertEqual(cfg["mesh_params"]["surface_level"], original_level)
        self.assertNotIn("maxFaceThicknessRatio", cfg["layers"])

    def test_fit_meets_target_without_coarsening(self):
        cfg = self._cfg(40, fit=True)
        original_level = list(cfg["mesh_params"]["surface_level"])
        res = resolve_layers(cfg, BOUNDS)
        self.assertTrue(res["fit_applied"])
        self.assertFalse(res["clamped"])
        self.assertEqual(cfg["mesh_params"]["surface_level"], original_level)
        self.assertGreater(cfg["layers"]["maxFaceThicknessRatio"], 0.5)
        self.assertLessEqual(cfg["layers"]["maxFaceThicknessRatio"], 0.8)
        self.assertAlmostEqual(res["y_plus_effective"], 40.0, delta=0.5)

    def test_fit_never_changes_surface_level(self):
        # y+ 100 needs a ratio beyond the 0.8 cap; the fit declines and keeps the
        # plain clamp rather than touching the surface resolution.
        cfg = self._cfg(100, fit=True)
        original_level = list(cfg["mesh_params"]["surface_level"])
        res = resolve_layers(cfg, BOUNDS)
        self.assertFalse(res["fit_applied"])
        self.assertTrue(res["clamped"])
        self.assertEqual(cfg["mesh_params"]["surface_level"], original_level)

    def test_impossible_target_falls_back_to_clamp(self):
        cfg = self._cfg(200)
        cfg["mesh_params"]["base_cell_size"] = 1e-4
        cfg["mesh_params"]["surface_level"] = [0, 0]
        res = resolve_layers(cfg, BOUNDS)
        self.assertTrue(res["clamped"])
        self.assertFalse(res["fit_applied"])
        self.assertEqual(cfg["mesh_params"]["surface_level"], [0, 0])

    def test_fit_not_needed_when_target_fits(self):
        cfg = self._cfg(5)
        res = resolve_layers(cfg, BOUNDS)
        self.assertFalse(res["clamped"])
        self.assertFalse(res["fit_applied"])

    def test_explicit_first_layer_ignores_fit(self):
        cfg = self._cfg(40)
        cfg["layers"].update(relativeSizes=False, first_layer_thickness=2e-5)
        res = resolve_layers(cfg, BOUNDS, explicit_first_layer=True)
        self.assertFalse(res["fit_applied"])
        self.assertEqual(cfg["layers"]["first_layer_thickness"], 2e-5)

    def test_default_config_has_fit_off(self):
        self.assertIs(DEFAULT_CONFIG["layers"]["y_plus_fit"], False)

    def test_fitted_ratio_reaches_emitted_dict(self):
        cfg = deep_merge(DEFAULT_CONFIG, {
            "stl_files": ["body.stl"],
            "flow": {"velocity": U, "direction": "-z", "ground_mode": "moving"},
        })
        cfg["stl_names"] = ["body"]
        cfg["domain_box"] = {"min": [0.0, 0.0, -2.0], "max": [4.0, 3.0, 6.0]}
        cfg["layers"] = dict(cfg["layers"], y_plus_target=40, y_plus_fit=True,
                             n_layers=3, expansion_ratio=1.2)
        cfg["mesh_params"] = compute_mesh_params(cfg, ((-0.5, 0.0, -1.5), (0.5, 1.0, 1.5)))
        resolve_layers(cfg, ((-0.5, 0.0, -1.5), (0.5, 1.0, 1.5)))
        self.assertIn("maxFaceThicknessRatio", cfg["layers"])
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "system").mkdir()
            emit_mesh_files_from_config(cfg, case)
            text = (case / "system" / "snappyHexMeshDict").read_text(encoding="utf-8")
        self.assertIn(f"maxFaceThicknessRatio   {cfg['layers']['maxFaceThicknessRatio']:g}", text)


class TestPerSurfaceLevelEmission(unittest.TestCase):
    def _dict_text(self):
        cfg = deep_merge(DEFAULT_CONFIG, {
            "stl_files": ["body.stl", "wing.stl"],
            "flow": {"velocity": U, "direction": "-z", "ground_mode": "moving"},
        })
        cfg["stl_names"] = ["body", "wing"]
        cfg["domain_box"] = {"min": [0.0, 0.0, -2.0], "max": [4.0, 3.0, 6.0]}
        cfg["mesh_params"] = compute_mesh_params(cfg, ((-0.5, 0.0, -1.5), (0.5, 1.0, 1.5)))
        cfg["mesh_params"]["surface_levels"] = {
            "wing": {"surface_level": [4, 7], "edge_level": 8},
        }
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "system").mkdir()
            emit_mesh_files_from_config(cfg, case)
            return (case / "system" / "snappyHexMeshDict").read_text(encoding="utf-8")

    def test_per_surface_level_emitted(self):
        text = self._dict_text()
        # body keeps the global level; wing uses its own.
        self.assertIn("body { level (4 5);", text)
        self.assertIn("wing { level (4 7);", text)
        self.assertIn('file "wing.eMesh"; level 8;', text)

    def test_per_surface_layer_override_emitted(self):
        cfg = deep_merge(DEFAULT_CONFIG, {
            "stl_files": ["body.stl", "bracket.stl"],
            "flow": {"velocity": U, "direction": "-z", "ground_mode": "moving"},
        })
        cfg["stl_names"] = ["body", "bracket"]
        cfg["domain_box"] = {"min": [0.0, 0.0, -2.0], "max": [4.0, 3.0, 6.0]}
        cfg["layers"] = dict(cfg["layers"], n_layers=8, y_plus_target=30)
        cfg["mesh_params"] = compute_mesh_params(cfg, ((-0.5, 0.0, -1.5), (0.5, 1.0, 1.5)))
        cfg["mesh_params"]["layer_overrides"] = {"bracket": 0}
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "system").mkdir()
            emit_mesh_files_from_config(cfg, case)
            text = (case / "system" / "snappyHexMeshDict").read_text(encoding="utf-8")
        self.assertIn('"body" { nSurfaceLayers 8; }', text)
        self.assertIn('"bracket" { nSurfaceLayers 0; }', text)


if __name__ == "__main__":
    unittest.main()


class TestYPlusCorrelation(unittest.TestCase):
    """layers.y_plus_correlation: 'auto' switches to Blasius below Re 5e5, 'turbulent' never does."""

    def test_auto_uses_laminar_branch_below_switch(self):
        # Tyrrell-like: 30 m/s on a 0.25 m flow length is Re ~4.9e5, just below the switch.
        lam = estimate_friction_velocity(30.0, NU, 0.25)
        turb = estimate_friction_velocity(30.0, NU, 0.25, "turbulent")
        re = 30.0 * 0.25 / NU
        self.assertLess(re, 5.0e5)
        self.assertAlmostEqual(lam, 30.0 * math.sqrt(0.5 * 1.328 / math.sqrt(re)), places=9)
        self.assertAlmostEqual(turb, 30.0 * math.sqrt(0.5 * 0.026 * re ** (-1.0 / 7.0)), places=9)
        # The laminar mean Cf is about half the turbulent local Cf here.
        self.assertGreater(turb / lam, 1.35)

    def test_branches_agree_above_switch(self):
        self.assertEqual(estimate_friction_velocity(U, NU, 3.0),
                         estimate_friction_velocity(U, NU, 3.0, "turbulent"))

    def test_resolve_layers_records_and_applies_correlation(self):
        small = ((-0.1, 0.0, -0.25), (0.1, 0.1, 0.0))  # 0.25 m flow length
        cfg_auto = full_cfg("standard")
        cfg_auto["flow"]["velocity"] = 30.0
        cfg_turb = full_cfg("standard")
        cfg_turb["flow"]["velocity"] = 30.0
        cfg_turb["layers"]["y_plus_correlation"] = "turbulent"
        res_auto = resolve_layers(cfg_auto, small)
        res_turb = resolve_layers(cfg_turb, small)
        self.assertEqual(res_auto["y_plus_correlation"], "auto")
        self.assertEqual(res_turb["y_plus_correlation"], "turbulent")
        self.assertGreater(res_turb["u_tau"], res_auto["u_tau"])
        self.assertLess(res_turb["requested_thickness"], res_auto["requested_thickness"])

    def test_default_is_auto(self):
        self.assertEqual(DEFAULT_CONFIG["layers"]["y_plus_correlation"], "auto")


class TestYPlusInfeasibleFlag(unittest.TestCase):
    """resolved['y_plus_infeasible'] marks a maxFaceThicknessRatio clamp, not a stack-cap clamp."""

    def _cfg(self, target):
        cfg = base_cfg("standard")
        cfg["layers"]["y_plus_target"] = target
        return cfg

    def test_ratio_clamp_sets_flag(self):
        res = resolve_layers(self._cfg(40), BOUNDS)
        self.assertTrue(res["clamped"])
        self.assertTrue(res["y_plus_infeasible"])

    def test_buildable_target_leaves_flag_false(self):
        res = resolve_layers(self._cfg(5), BOUNDS)
        self.assertFalse(res["y_plus_infeasible"])

    def test_successful_fit_leaves_flag_false(self):
        cfg = self._cfg(40)
        cfg["layers"]["y_plus_fit"] = True
        res = resolve_layers(cfg, BOUNDS)
        self.assertTrue(res["fit_applied"])
        self.assertFalse(res["y_plus_infeasible"])

    def test_stack_cap_alone_does_not_set_flag(self):
        cfg = self._cfg(5)
        cfg["layers"]["max_stack_m"] = 1e-6
        res = resolve_layers(cfg, BOUNDS)
        self.assertTrue(res.get("gap_clamped"))
        self.assertFalse(res["y_plus_infeasible"])

    def test_default_is_clamp(self):
        self.assertEqual(DEFAULT_CONFIG["layers"]["y_plus_infeasible"], "clamp")
