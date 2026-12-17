#!/usr/bin/env python3
"""Read-only consistency checks between the active study plan and study artifacts.

Run from the repository root:

    python benchmarks/check_plan.py

It prints one line per failed check and exits non-zero if any check fails.
The checker never modifies files or runs OpenFOAM; it only compares the plan text with the
machine-readable design artifacts and key code constants.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
PLAN_PATH = REPO_ROOT / "benchmarks" / "sensitivity" / "notes" / "mesh_setting_from_zero.md"
SPACES_DIR = REPO_ROOT / "benchmarks" / "sensitivity" / "spaces"
DRAFTS_DIR = REPO_ROOT / "benchmarks" / "sensitivity" / "drafts"
PHASE1_PATH = REPO_ROOT / "benchmarks" / "phase1.py"


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _section(text: str, heading: str) -> str:
    """Return text from heading up to the next markdown heading of the same or higher level."""
    lines = text.splitlines()
    start = None
    level = len(heading) - len(heading.lstrip("#"))
    for idx, line in enumerate(lines):
        if line.strip().startswith(heading):
            start = idx
            break
    if start is None:
        return ""
    out = [lines[start]]
    for line in lines[start + 1:]:
        if re.match(r"^#{1,%d}\s" % level, line):
            break
        out.append(line)
    return "\n".join(out)


def _table_text(section_text: str) -> str:
    return "\n".join(line for line in section_text.splitlines() if line.startswith("|"))


def _has_any(text: str, terms: Iterable[str]) -> bool:
    low = text.casefold()
    return any(term.casefold() in low for term in terms)


def _check_plan_text(plan: str) -> list[str]:
    failures: list[str] = []
    if "# RapidFOAM mesh-setting study from zero: study plan" not in plan:
        failures.append("plan title is not 'RapidFOAM mesh-setting study from zero: study plan'")
    rev_match = re.search(r"revision (\d+)", plan)
    if not rev_match:
        failures.append("plan front matter does not identify a revision")

    stale_phrases = [
        "Preset rebuild from zero",
        "§3.2 DrivAer solve check",
        "not yet run on the cluster",
        "DRAFT (",
        "proposed, declared before step 3",
        "superseded",
        "withdrawn",
    ]
    for phrase in stale_phrases:
        if phrase in plan:
            failures.append("stale phrase still present: %s" % phrase)
    for line in plan.splitlines():
        if "DrivAer budget case" in line and not any(
            qualifier in line.casefold()
            for qualifier in ("then-planned", "not a budget case", "phase 0 prototype", "former")
        ):
            failures.append("unqualified stale 'DrivAer budget case' wording: %s" % line.strip()[:120])
            break
    if re.search(r"\brevision (?:[1-9]|1[0-2])\b", plan):
        failures.append("old revision number remains in plan text")

    for num in range(1, 14):
        if not re.search(r"^## %d\. " % num, plan, re.M):
            failures.append("missing section heading ## %d." % num)
    for sub in ("3.1", "3.2", "3.3", "3.4", "3.5"):
        if not re.search(r"^### %s " % re.escape(sub), plan, re.M):
            failures.append("missing subsection heading ### %s" % sub)

    # Every section reference should point to an existing section/subsection.
    headings = set(re.findall(r"^#{2,3} (\d+(?:\.\d+)?)\b", plan, re.M))
    for line in plan.splitlines():
        if "README" in line:
            continue
        for ref in sorted(set(re.findall(r"§(\d+(?:\.\d+)?)", line))):
            if ref not in headings:
                failures.append("section reference §%s has no matching heading" % ref)
    for item in sorted(set(re.findall(r"§12 item (\d+)", plan))):
        if not 1 <= int(item) <= 13:
            failures.append("§12 item %s is outside the 13 open items" % item)
    return failures


def _check_settings(plan: str) -> list[str]:
    failures: list[str] = []
    sys.path.insert(0, str(REPO_ROOT))
    try:
        from benchmarks.preset_space import PHASE1_SCREEN_LEVELS
    except Exception as exc:  # pragma: no cover - importer error
        return ["cannot import PHASE1_SCREEN_LEVELS: %s" % exc]

    s32 = _section(plan, "### 3.2")
    s33 = _section(plan, "### 3.3")
    s34 = _section(plan, "### 3.4")
    t32 = _table_text(s32)

    screen_aliases = {
        "featureAngle": ["featureAngle"],
        "nSmoothSurfaceNormals": ["nSmoothSurfaceNormals"],
        "nSmoothThickness": ["nSmoothThickness"],
        "implicitFeatureSnap": ["implicitFeatureSnap"],
        "nSmoothPatch": ["nSmoothPatch"],
        "feature_angle_pair": ["feature pair", "feature_angle_pair", "resolveFeatureAngle"],
        "maxThicknessToMedialRatio": ["maxThicknessToMedialRatio"],
        "min_thickness_ratio": ["min_thickness_ratio"],
        "two_pass": ["two_pass", "two-pass"],
        "layering_pass_gate": ["layering_pass_gate", "layering-pass"],
        "relaxed_tier": ["relaxed_tier", "relaxed tier", "nRelaxedIter"],
        "detectExtrusionIsland": ["detectExtrusionIsland"],
        "maxFaceThicknessRatio": ["maxFaceThicknessRatio"],
        "slipFeatureAngle": ["slipFeatureAngle"],
        "minMedialAxisAngle": ["minMedialAxisAngle"],
        "nSmoothNormals": ["nSmoothNormals"],
    }
    if set(screen_aliases) != set(PHASE1_SCREEN_LEVELS):
        failures.append("checker screen-factor map is out of date with PHASE1_SCREEN_LEVELS")
    for factor, aliases in screen_aliases.items():
        if not _has_any(s33, aliases):
            failures.append("Phase-1 screen factor %s missing from §3.3" % factor)
        if factor in PHASE1_SCREEN_LEVELS and _has_any(t32, aliases):
            failures.append("Phase-1 screen factor %s appears in the §3.2 fixed table" % factor)

    other_tested = {
        "nSolveIter": ["nSolveIter"],
        "nFeatureSnapIter": ["nFeatureSnapIter"],
        "nRelaxIter": ["nRelaxIter"],
        "nLayerIter": ["nLayerIter"],
        "auto_gap": ["auto_gap"],
        "wall treatment": ["nutUSpaldingWallFunction", "nutkWallFunction"],
        "schemes": ["bounded Gauss limitedLinear 1", "linearUpwindV"],
        "nCellsBetweenLevels": ["nCellsBetweenLevels"],
    }
    for label, aliases in other_tested.items():
        if not _has_any(s33, aliases):
            failures.append("Phase-1-tested setting %s missing from §3.3" % label)
        if _has_any(t32, aliases):
            failures.append("Phase-1-tested setting %s appears in the §3.2 fixed table" % label)

    spec = _read_json(SPACES_DIR / "preset_from_zero.json")
    dim_terms = {
        "surface_size": ["surface cell", "surface size"],
        "depth": ["level depth"],
        "edge_offset": ["edge refinement"],
        "wake_offset": ["near-wake level"],
        "wake_length": ["near-wake length"],
        "ground_gap": ["ground-gap"],
        "y_plus": ["y⁺", "y+"],
        "n_layers": ["layer count"],
        "expansion": ["expansion ratio"],
        "u_scheme": ["U convection scheme"],
    }
    if len(spec["dims"]) != 10:
        failures.append("spec does not declare ten search dimensions")
    for dim in spec["dims"]:
        if dim["name"] not in dim_terms:
            failures.append("no §3.4 check term for spec dimension %s" % dim["name"])
        elif not _has_any(s34, dim_terms[dim["name"]]):
            failures.append("search dimension %s missing from §3.4" % dim["name"])
    return failures


def _check_artifacts(plan: str) -> list[str]:
    failures: list[str] = []
    design = _read_json(SPACES_DIR / "phase1_step3_design.json")
    if design.get("n_factors") != 16 or len(design.get("factors", [])) != 16:
        failures.append("step-3 design does not have 16 factors")
    if design.get("n_runs") != 256:
        failures.append("step-3 design does not have 256 runs")
    if "256" not in plan:
        failures.append("plan does not state the 256-run step-3 design")
    if not _has_any(plan, ["16 settings", "16 factors", "sixteen settings"]):
        failures.append("plan does not state the 16 settings/factors of step 3")

    spec = _read_json(SPACES_DIR / "preset_from_zero.json")
    y_plus = next((d for d in spec["dims"] if d["name"] == "y_plus"), None)
    if not y_plus or y_plus.get("low") != 30 or y_plus.get("high") != 80:
        failures.append("spec y_plus range is not 30–80")
    for term in ("30–80", "0.0018", "14,310,594", "46", "1.05", "16/24/32/40/48"):
        if term not in plan:
            failures.append("plan is missing key value/term %s" % term)

    p1 = PHASE1_PATH.read_text(encoding="utf-8")
    for token in ("STEP2_BUDGETS", "STEP2_CAPS", "STEP7_VARIANTS", "STEP9_FACTORS", "TUNING_BENCHMARKS"):
        if token not in p1:
            failures.append("phase1.py no longer defines %s" % token)
    # Tuning cases count from the source tuple: parse the tuple literal safely.
    match = re.search(r"TUNING_BENCHMARKS = \((.*?)\)", p1, re.S)
    if not match:
        failures.append("cannot read TUNING_BENCHMARKS from phase1.py")
    elif len(re.findall(r'"[^"]+"', match.group(1))) != 10:
        failures.append("TUNING_BENCHMARKS in phase1.py is not ten cases")
    if "ten tuning" not in plan.casefold() and "10 tuning" not in plan.casefold():
        failures.append("plan does not state ten tuning cases")

    draft = _read_json(DRAFTS_DIR / "preset_from_zero.json")
    rev_match = re.search(r"revision (\d+)", plan)
    rev = rev_match.group(1) if rev_match else "?"
    if ("revision %s" % rev) not in draft.get("status", ""):
        failures.append("study draft metadata does not name revision %s" % rev)
    if "section 3.2/3.3 fixed overrides" in draft.get("status", ""):
        failures.append("study draft metadata has stale section 3.2/3.3 wording")
    if ("revision %s" % rev) not in draft.get("question", "") or ("revision %s" % rev) not in draft.get("decision", ""):
        failures.append("study draft question/decision does not name revision %s" % rev)
    # phase1.py docstring is updated with the plan revision; keep a soft check here.
    if ("plan revision %s" % rev) not in p1[:400]:
        failures.append("phase1.py docstring does not name plan revision %s" % rev)
    repeat = _read_json(SPACES_DIR / "repeatability.json")
    if ("revision %s" % rev) not in repeat.get("status", ""):
        failures.append("repeatability metadata does not name plan revision %s" % rev)
    return failures


def check_plan(plan_path: Path = PLAN_PATH) -> list[str]:
    """Return a list of failed checks for the plan at plan_path (empty means clean)."""
    plan_path = Path(plan_path)
    if not plan_path.is_file():
        return ["plan not found: %s" % plan_path]
    plan = plan_path.read_text(encoding="utf-8")
    failures = _check_plan_text(plan)
    failures.extend(_check_settings(plan))
    failures.extend(_check_artifacts(plan))
    return failures


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", nargs="?", type=Path, default=PLAN_PATH)
    args = parser.parse_args(argv)
    failures = check_plan(args.plan)
    if failures:
        for item in failures:
            print("FAIL: %s" % item)
        print("%d check(s) failed" % len(failures))
        return 1
    print("OK: plan and study artifacts are consistent")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
