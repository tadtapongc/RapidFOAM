"""Plan/code consistency checks for the active mesh-setting study plan."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks.check_plan import PLAN_PATH, check_plan  # noqa: E402


class StudyPlanConsistencyTests(unittest.TestCase):
    def test_active_plan_matches_artifacts(self):
        failures = check_plan()
        self.assertEqual(failures, [], "\n".join(failures))

    def test_plan_path_is_the_mesh_setting_plan(self):
        self.assertEqual(PLAN_PATH.name, "mesh_setting_from_zero.md")
        self.assertTrue(PLAN_PATH.is_file())


if __name__ == "__main__":
    unittest.main()
