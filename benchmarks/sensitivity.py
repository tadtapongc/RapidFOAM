#!/usr/bin/env python3
"""Sensitivity studies on the validation benchmarks.

A study (``benchmarks/sensitivity/<name>.json``) starts from one benchmark and
lists variants that each change a few config values (``overrides``, merged with
:func:`run_benchmark.merge_config`; ``null`` deletes a key). The recorded
benchmark run is the baseline. The kinds:

* ``presets`` (Stage 1): the shipped fidelity presets (``fast`` / ``standard`` /
  ``fine``) with no benchmark-specific mesh/layer overrides, scored against the
  benchmark's own fixed ``reference.json`` tolerances alongside cost (cells, hours).
* ``variants`` (Stage 2): one-at-a-time candidate default changes, each compared
  with the baseline.
* ``grid`` (Stage 3): a mesh-refinement ladder (coarse / medium / fine at a fixed
  ratio). The report gives the observed order of accuracy and the Grid Convergence
  Index.
* ``search`` (mesh-setting study, README-history section 10): many settings changed at once.
  A ``space`` of settings with discrete values is sampled (a seeded Latin
  hypercube) into combinations, each run on every ``cases`` benchmark; each
  combination is scored as the mean over geometry families of the error points
  to the wind tunnel, after the gates (no fatal mesh issue, not diverged, forces
  present, cell cap not reached), and checked against the preset's budget on a car.
* ``mesh`` (Stage 2 screen): candidate mesh-default changes judged on the mesh alone
  (boundary-layer coverage, mesh verdict, fatal issues, cells), each against an
  unchanged ``control`` variant meshed with the same code (``compare_to``). The
  study's ``common_overrides`` stop the solve after one iteration, so the screen
  costs only the meshing; force coefficients are not scored. A *focused* screen
  (``thresholds.focus_patches`` / ``guard_patches``, notes/endplate_layers.md) judges
  named patches instead: their in-band first-cell share (``"wall_cells": true`` makes
  each job run ``benchmarks/cfmesh/wall_cells.py``) and snappy's average layer count.
  ``"parts"`` as a patch list means every STL part of the case; ``guard_each_patch``
  guards each patch on its own, and ``focus_any_patch_gain_pts`` gains on any one part
  (notes/global_layer_settings.md).

A variant may name a ``base`` (``"<study>/<variant>"``): that variant's overrides
and core count are applied first, then the study's ``common_overrides``, then the
variant's own, so a candidate is exactly "the Stage 1 preset plus one change".

The pass criteria (``thresholds``) and their meaning (``decision``) are written in
the study file before any variant is run and are not changed afterwards.

Examples:
    python benchmarks/sensitivity.py list
    python benchmarks/sensitivity.py generate grid_ahmed_25deg [--variant fine] [--dry-run]
    python benchmarks/sensitivity.py evaluate grid_ahmed_25deg --record
    python benchmarks/sensitivity.py plan search_fast_r1
    python benchmarks/sensitivity.py generate search_fast_r1 [--combo c03] [--role tuning]
"""

from __future__ import annotations

import argparse
import datetime
import filecmp
import json
import math
import os
import platform
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

BENCHMARKS_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCHMARKS_DIR.parent
STUDIES_DIR = BENCHMARKS_DIR / "sensitivity"
for _path in (REPO_ROOT / "src", REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmarks.run_benchmark import (  # noqa: E402
    discover_benchmarks,
    evaluate_benchmark,
    generate_benchmark_case,
    load_benchmark_spec,
    merge_config,
)
from rapidfoam.postproc.checkmesh import mesh_quality_report  # noqa: E402
from rapidfoam.postproc.gridstudy import _gci_pct, _richardson_p  # noqa: E402
from rapidfoam.postproc.patchsets import is_domain_patch  # noqa: E402
from rapidfoam.postproc.summary import mesh_fatal_issues  # noqa: E402

STUDY_KINDS = ("presets", "variants", "grid", "mesh", "search")
_VERDICT_ORDER = ("good", "usable", "marginal", "bad")
_FIDELITIES = ("fast", "standard", "fine")
_CLOCK_RE = re.compile(r"ClockTime\s*=\s*([0-9]+(?:\.[0-9]+)?)\s*s")
_MESH_TIME_RE = re.compile(r"Finished meshing in\s*=\s*([0-9]+(?:\.[0-9]+)?)\s*s")


def discover_studies(root: Path = STUDIES_DIR) -> dict[str, Path]:
    """Return sorted ``{name: path}`` of the study files.

    Finished studies live in ``<root>/archive/`` (moved 2026-12-16 so the folder holds only the
    current plan); they stay loadable by name, and a current study of the same name wins.
    """
    found = {p.stem: p for p in (root / "archive").glob("*.json")}
    found.update({p.stem: p for p in root.glob("*.json")})
    return dict(sorted(found.items()))


def load_study(name: str, root: Path = STUDIES_DIR) -> dict[str, Any]:
    studies = discover_studies(root)
    if name not in studies:
        raise KeyError(f"Unknown study {name!r}. Available: {sorted(studies)}")
    study = json.loads(studies[name].read_text(encoding="utf-8"))
    problems = check_study(study, name)
    if problems:
        raise ValueError(f"Study {name!r} is invalid: " + "; ".join(problems))
    return study


def check_study(study: dict[str, Any], name: str | None = None) -> list[str]:
    """Return a list of problems with a study definition (empty when valid)."""
    problems: list[str] = []
    if name is not None and study.get("name") != name:
        problems.append(f"name {study.get('name')!r} does not match the file name {name!r}")
    if study.get("kind") not in STUDY_KINDS:
        problems.append(f"kind must be one of {STUDY_KINDS}")
    if study.get("kind") == "search":
        for key in ("question", "decision"):
            if not str(study.get(key, "")).strip():
                problems.append(f"'{key}' is required")
        return problems + check_search(study)
    stage = study.get("stage")
    if stage is not None and (not isinstance(stage, int) or isinstance(stage, bool) or stage not in (1, 2, 3)):
        problems.append("stage must be 1, 2, or 3 when specified")
    if study.get("benchmark") not in discover_benchmarks():
        problems.append(f"unknown benchmark {study.get('benchmark')!r}")
    for key in ("question", "decision"):
        if not str(study.get(key, "")).strip():
            problems.append(f"'{key}' is required")
    if not isinstance(study.get("thresholds"), dict) or not study["thresholds"]:
        problems.append("'thresholds' is required (fixed before running)")
    variants = study.get("variants") or []
    names = [v.get("name") for v in variants]
    if not variants:
        problems.append("at least one variant is required")
    if len(set(names)) != len(names) or any(not n for n in names):
        problems.append("variant names must be present and unique")
    for v in variants:
        if not isinstance(v.get("overrides"), dict):
            problems.append(f"variant {v.get('name')!r} needs an 'overrides' object")
    if study.get("kind") == "presets":
        for v in variants:
            ov = v.get("overrides") if isinstance(v.get("overrides"), dict) else {}
            if ov.get("fidelity") not in _FIDELITIES:
                problems.append(f"preset variant {v.get('name')!r} must set overrides.fidelity to one of {_FIDELITIES}")
    if study.get("kind") == "grid":
        # The ladder is every entry with a position; the baseline may stand outside it
        # (position null) when its settings differ from the ladder's.
        raw = [study.get("baseline", {}).get("position")] + [v.get("position") for v in variants]
        positions = sorted(p for p in raw if p is not None)
        if positions != list(range(len(positions))) or len(positions) < 3:
            problems.append("grid positions must be 0..n-1 without gaps, with at least three levels")
        if not isinstance(study.get("refinement_ratio"), (int, float)) or study["refinement_ratio"] <= 1.0:
            problems.append("grid studies need a refinement_ratio > 1")
    problems += _check_focus(study)
    if "common_overrides" in study and not isinstance(study["common_overrides"], dict):
        problems.append("'common_overrides' must be an object")
    for v in variants:
        if v.get("base") is None:
            continue
        try:
            base_variant(v["base"])
        except (KeyError, ValueError) as exc:
            problems.append(f"variant {v.get('name')!r}: base {v['base']!r} not found ({exc})")
    controlled = study.get("kind") == "mesh" or any(v.get("compare_to") is not None for v in variants)
    if controlled:
        by_name = {v.get("name"): v for v in variants}
        controls = [v for v in variants if v.get("compare_to") is None]
        if not controls:
            problems.append("a controlled study needs at least one control variant (no 'compare_to')")
        for v in variants:
            target = v.get("compare_to")
            if target is None:
                continue
            if target not in by_name or by_name[target].get("compare_to") is not None:
                problems.append(f"variant {v.get('name')!r}: compare_to {target!r} must name a control variant")
            elif by_name[target].get("base") != v.get("base"):
                problems.append(f"variant {v.get('name')!r} and its control {target!r} must share the same base")
            if not v.get("overrides"):
                problems.append(f"candidate {v.get('name')!r} changes nothing")
    return problems


_FOCUS_KEYS = ("focus_in_band_gain_pts", "focus_layers_gain", "focus_any_patch_gain_pts")
_IN_BAND_KEYS = ("focus_in_band_gain_pts", "focus_any_patch_gain_pts", "guard_in_band_drop_pts")
PARTS = "parts"  # a patch list meaning "every STL part of the case" (its case_config.json)


def _check_focus(study: dict[str, Any]) -> list[str]:
    """Problems with a focused mesh screen's patch lists and thresholds."""
    th = study.get("thresholds") if isinstance(study.get("thresholds"), dict) else {}
    used = [k for k in _FOCUS_KEYS + ("guard_in_band_drop_pts",) if th.get(k) is not None]
    if not used:
        return []
    problems: list[str] = []
    if study.get("kind") != "mesh":
        problems.append(f"{', '.join(used)} only apply to kind 'mesh'")
    for key, lists in (("focus_patches", _FOCUS_KEYS), ("guard_patches", ("guard_in_band_drop_pts",))):
        if any(th.get(k) is not None for k in lists):
            names = th.get(key)
            if names == PARTS:
                continue
            if not isinstance(names, list) or not names or not all(isinstance(n, str) and n for n in names):
                problems.append(f"thresholds.{key} must be \"{PARTS}\" or a non-empty list of patch names")
    if "guard_each_patch" in th and not isinstance(th["guard_each_patch"], bool):
        problems.append("thresholds.guard_each_patch must be true or false")
    for key in used:
        value = th[key]
        if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
            problems.append(f"thresholds.{key} must be a nonnegative number")
    if any(th.get(k) is not None for k in _IN_BAND_KEYS) and study.get("wall_cells") is not True:
        problems.append("in-band thresholds need \"wall_cells\": true (the job measures first-cell heights)")
    return problems


def base_variant(ref: str, root: Path = STUDIES_DIR) -> dict[str, Any]:
    """The variant ``"<study>/<variant>"`` a candidate builds on (read without validation)."""
    study_name, sep, variant_name = str(ref).partition("/")
    path = discover_studies(root).get(study_name)
    if not sep or path is None:
        raise KeyError(f"no study {study_name!r}")
    study = json.loads(path.read_text(encoding="utf-8"))
    for variant in study.get("variants") or []:
        if variant.get("name") == variant_name:
            if variant.get("base") is not None:
                raise ValueError("a base may not have a base of its own")
            return variant
    raise KeyError(f"no variant {variant_name!r} in {study_name!r}")


def variant_case_name(study_name: str, variant_name: str) -> str:
    return f"sens_{study_name}_{variant_name}"


def variant_overrides(study: dict[str, Any], variant: dict[str, Any]) -> dict[str, Any]:
    """The variant's own config overrides, plus its case name and core count."""
    overrides = json.loads(json.dumps(variant["overrides"]))
    overrides["case_name"] = variant_case_name(study["name"], variant["name"])
    n_procs = variant.get("n_procs")
    if not n_procs and variant.get("base") is not None:
        n_procs = base_variant(variant["base"]).get("n_procs")
    if n_procs:
        overrides.setdefault("parallel", {})["n_procs"] = int(n_procs)
    return overrides


def variant_override_layers(study: dict[str, Any], variant: dict[str, Any]) -> list[dict[str, Any]]:
    """Every override a variant's case is generated with, in the order they are merged.

    The base variant's overrides, then the study's ``common_overrides``, then the
    variant's own. Merging in order matters: a base that deletes ``layers`` (falling
    back to the preset) followed by a candidate that sets one ``layers`` key yields
    "preset plus that key", not the benchmark's own layer block.
    """
    layers: list[dict[str, Any]] = []
    if variant.get("base") is not None:
        layers.append(json.loads(json.dumps(base_variant(variant["base"])["overrides"])))
    if study.get("common_overrides"):
        layers.append(json.loads(json.dumps(study["common_overrides"])))
    layers.append(variant_overrides(study, variant))
    return layers


def generate_study(name: str, *, only: str | None = None, dry_run: bool = False,
                   cases_root: Path | None = None) -> list[Path]:
    """Generate the case of every variant (or only ``only``)."""
    study = load_study(name)
    root = cases_root or (REPO_ROOT / "cases")
    written: list[Path] = []
    for variant in study["variants"]:
        if only and variant["name"] != only:
            continue
        case_dir = root / variant_case_name(name, variant["name"])
        print(f"\n=== {name}: {variant['name']} -> {case_dir}")
        out = generate_benchmark_case(
            study["benchmark"],
            case_dir=case_dir,
            dry_run=dry_run,
            config_overrides=variant_override_layers(study, variant),
        )
        if out is not None:
            if study.get("wall_cells") and not dry_run:
                # The job measures its first wall-cell heights after renumbering (in-band share).
                from benchmarks.cfmesh.cfmesh_twin import prepare_control

                prepare_control(Path(out))
            written.append(Path(out))
    return written


def _pct(value: float | None, ref: float | None) -> float | None:
    if value is None or ref is None or ref == 0:
        return None
    return (value / ref - 1.0) * 100.0


def read_stage_hours(case_dir: Path | None) -> dict[str, float] | None:
    """Wall hours by stage from the ``log.timing`` stage clock written by ``run.sh``.

    ``wall`` is the budget-run wall time of the from-zero plan (§6): job start to the end
    of the solver, so queue wait, reconstruction and post-processing are excluded.
    ``mesh`` and ``solve`` are the meshing stages and the solver alone. Each is present
    only when both of its marks are; None without a readable clock.
    """
    if case_dir is None:
        return None
    path = Path(case_dir) / "log.timing"
    if not path.is_file():
        return None
    marks: dict[str, int] = {}
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].isdigit():
                marks[parts[0]] = int(parts[1])
    except OSError:
        return None
    out: dict[str, float] = {}
    for name, start, end in (("wall", "job_start", "solver_end"), ("mesh", "mesh_start", "mesh_end"),
                             ("solve", "solver_start", "solver_end")):
        if start in marks and end in marks and marks[end] >= marks[start]:
            out[name] = round((marks[end] - marks[start]) / 3600.0, 3)
    return out or None


def _read_clock_hours(case_dir: Path | None) -> float | None:
    """Mesh + solve wall-clock hours of a run.

    The budget wall time from the ``log.timing`` stage clock when the case has one
    (:func:`read_stage_hours`); otherwise, for cases generated before it, the sum of the
    snappyHexMesh passes and the simpleFoam ClockTime from the OpenFOAM logs.
    """
    if case_dir is None or not case_dir.is_dir():
        return None
    stages = read_stage_hours(case_dir)
    if stages and "wall" in stages:
        return round(stages["wall"], 2)
    total_s = 0.0
    found = False
    for log_name, pattern in (
        ("log.snappyHexMesh", _MESH_TIME_RE),
        ("log.snappyHexMesh.layering", _MESH_TIME_RE),
        ("log.simpleFoam", _CLOCK_RE),
    ):
        log_path = case_dir / log_name
        if not log_path.is_file():
            continue
        try:
            text = log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        matches = pattern.findall(text)
        if matches:
            total_s += float(matches[-1])
            found = True
    return round(total_s / 3600.0, 2) if found else None


_EXTRUDE_RE = re.compile(r"^Extruding (\d+) out of (\d+) faces", re.M)


def read_layer_extrusion(case_dir: Path) -> float | None:
    """Fraction of the wall faces snappyHexMesh kept prism layers on, from its last layer pass.

    Reads the final ``Extruding N out of M faces`` line of ``log.snappyHexMesh.layering``
    (or ``log.snappyHexMesh`` when layering ran in one step). None when no log has one.
    """
    for name in ("log.snappyHexMesh.layering", "log.snappyHexMesh"):
        path = Path(case_dir) / name
        if not path.is_file():
            continue
        found = _EXTRUDE_RE.findall(path.read_text(encoding="utf-8", errors="replace"))
        if found:
            done, total = (int(v) for v in found[-1])
            return done / total if total else None
    return None


_JOB_LOG_RE = re.compile(r"_(\d+)\.log$")
_JOB_FIELD_RE = re.compile(r"^(Job ID|Node|Cores|Started)\s*:\s*(.+?)\s*$", re.MULTILINE)
_JOB_END_RE = re.compile(r"^Job finished at\s+(.+?)\s*$", re.MULTILINE)
_FOAM_BUILD_RE = re.compile(r"^Build\s*:\s*(.+?)\s*$", re.MULTILINE)


def _parse_job_date(text: str | None) -> str | None:
    """``date`` output such as ``Tue Dec  8 20:10:18 +07 2026`` as ISO 8601, or None."""
    if not text:
        return None
    norm = re.sub(r"\s+", " ", text.strip())
    norm = re.sub(r" ([+-]\d{2}) ", r" \g<1>00 ", norm)  # "+07" -> "+0700" for %z
    try:
        return datetime.datetime.strptime(norm, "%a %b %d %H:%M:%S %z %Y").isoformat()
    except ValueError:
        return None


def run_provenance(case_dir: Path) -> dict[str, Any]:
    """Where and how a finished case ran, read from its own files (nothing is guessed).

    The SLURM job log (``<case>_<jobid>.log``, written by the generated ``run.sh``) gives
    the job id, node, cores and start/end; the ``log.simpleFoam`` header (else
    ``log.snappyHexMesh``) gives the OpenFOAM build. A case resubmitted more than once
    keeps every job id; the fields describe the newest job. Missing items stay None.
    """
    prov: dict[str, Any] = {
        "job_id": None, "job_ids": [], "node": None, "cores": None,
        "started": None, "finished": None, "elapsed_hours": None, "openfoam_build": None,
    }
    jobs = []
    for path in case_dir.glob(f"{case_dir.name}_*.log"):
        m = _JOB_LOG_RE.search(path.name)
        if m:
            jobs.append((int(m.group(1)), path))
    if jobs:
        jobs.sort()
        prov["job_ids"] = [j for j, _ in jobs]
        job_id, path = jobs[-1]
        prov["job_id"] = job_id
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        fields = {k: v for k, v in _JOB_FIELD_RE.findall(text)}
        prov["node"] = fields.get("Node")
        cores = fields.get("Cores", "")
        prov["cores"] = int(cores) if cores.isdigit() else None
        prov["started"] = _parse_job_date(fields.get("Started"))
        end = _JOB_END_RE.findall(text)
        prov["finished"] = _parse_job_date(end[-1]) if end else None
        if prov["started"] and prov["finished"]:
            span = datetime.datetime.fromisoformat(prov["finished"]) - datetime.datetime.fromisoformat(prov["started"])
            prov["elapsed_hours"] = round(span.total_seconds() / 3600.0, 3)
    for log_name in ("log.simpleFoam", "log.snappyHexMesh"):
        log_path = case_dir / log_name
        if not log_path.is_file():
            continue
        try:
            with log_path.open(encoding="utf-8", errors="replace") as fh:
                head = "".join(fh.readline() for _ in range(40))
        except OSError:
            continue
        m = _FOAM_BUILD_RE.search(head)
        if m:
            prov["openfoam_build"] = m.group(1)
            break
    return prov


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def evaluator_provenance(cases_root: Path) -> dict[str, Any]:
    """The code and machine that produced a results file (the evaluation, not the runs)."""
    from rapidfoam import __version__

    status = _git("status", "--porcelain", "--untracked-files=no")
    return {
        "git_commit": _git("rev-parse", "HEAD"),
        "git_dirty": None if status is None else bool(status),
        "rapidfoam_version": __version__,
        "python": platform.python_version(),
        "host": platform.node(),
        "cases_root": str(cases_root),
    }


def _baseline_entry(study: dict[str, Any]) -> dict[str, Any]:
    path = BENCHMARKS_DIR / study["benchmark"] / "results.json"
    rec = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    rec_case = rec.get("case_dir")
    case_path = (REPO_ROOT / rec_case) if isinstance(rec_case, str) and rec_case else None
    return {
        "name": "baseline",
        "label": study.get("baseline", {}).get("label", "recorded benchmark run"),
        "position": study.get("baseline", {}).get("position"),
        "cd": rec.get("cd_sim"),
        "cl": rec.get("cl_sim"),
        "cd_ref": rec.get("cd_ref"),
        "cl_ref": rec.get("cl_ref"),
        "cd_ok": rec.get("cd_ok"),
        "cl_ok": rec.get("cl_ok"),
        "passed": rec.get("passed"),
        "usable": rec.get("usable"),
        "status": rec.get("status"),
        "cells": rec.get("mesh_cells"),
        "hours": _read_clock_hours(case_path),
        "mesh_verdict": rec.get("mesh_verdict"),
        "case_dir": rec_case,
        "run": bool(rec),
    }


def mesh_metrics(mesh: dict[str, Any]) -> dict[str, Any]:
    """The numbers a mesh screen compares, from a :func:`mesh_quality_report` summary.

    ``stack_fraction`` is snappy's achieved/target layer count averaged over the body
    (non-domain) patches, weighted by face count; ``first_layer`` is the fraction of
    body faces that carry at least one prism layer (from the preserved layer field).
    ``thickness_built`` is snappy's "overall thickness [%]" (the thickness fraction of
    the target stack), averaged over the same body patches weighted by face count, and
    is None when any body patch lacks the final-table value (missing counts as fail,
    plan §6 Phase 1 bar rule 3).
    """
    faces = 0.0
    weighted = 0.0
    patches: dict[str, float] = {}
    patch_layers: dict[str, dict[str, float]] = {}
    thickness_faces = 0.0
    thickness_weighted = 0.0
    thickness_patches: dict[str, float] = {}
    thickness_missing: list[str] = []
    for patch, entry in (mesh.get("layers") or {}).items():
        count, coverage, achieved = entry.get("faces"), entry.get("coverage"), entry.get("layers")
        if isinstance(count, (int, float)) and count > 0 and isinstance(achieved, (int, float)):
            # Every patch, the ground included: a focused screen may name any of them.
            patch_layers[patch] = {"faces": count, "layers": float(achieved)}
        if is_domain_patch(patch):
            continue
        if isinstance(count, (int, float)) and count > 0:
            if isinstance(coverage, (int, float)):
                faces += count
                weighted += count * coverage
                patches[patch] = round(float(coverage), 4)
            fraction = entry.get("thickness_fraction")
            if isinstance(fraction, (int, float)) and not isinstance(fraction, bool):
                thickness_faces += count
                thickness_weighted += count * float(fraction)
                thickness_patches[patch] = round(float(fraction), 4)
            else:
                thickness_missing.append(patch)
    first = mesh.get("first_layer") if isinstance(mesh.get("first_layer"), dict) else {}
    body = first.get("body") if first.get("available") and isinstance(first.get("body"), dict) else {}
    stats = mesh.get("stats") if isinstance(mesh.get("stats"), dict) else {}
    cap = mesh.get("refinement_cap") if isinstance(mesh.get("refinement_cap"), dict) else {}
    wetted = 0.0
    patch_info = mesh.get("patches") if isinstance(mesh.get("patches"), dict) else {}
    for patch, info in patch_info.items():
        if is_domain_patch(patch) or not isinstance(info, dict):
            continue
        faces_i = info.get("faces")
        if isinstance(faces_i, (int, float)) and faces_i > 0:
            wetted += float(faces_i)
    if not wetted:
        for patch, info in (mesh.get("layers") or {}).items():
            if is_domain_patch(patch) or not isinstance(info, dict):
                continue
            faces_i = info.get("faces")
            if isinstance(faces_i, (int, float)) and faces_i > 0:
                wetted += float(faces_i)
    skew_faces = stats.get("highly_skew_faces")
    if isinstance(skew_faces, bool) or not isinstance(skew_faces, (int, float)):
        skew_faces = None
    return {
        "stack_fraction": round(weighted / faces, 4) if faces else None,
        "thickness_built": (
            round(thickness_weighted / thickness_faces, 4)
            if thickness_faces and not thickness_missing else None
        ),
        "thickness_patches": thickness_patches,
        "thickness_missing": thickness_missing,
        "first_layer": body.get("coverage"),
        "layer_patches": patches,
        "patch_layers": patch_layers,
        "skew_faces_gt4": skew_faces,
        "wetted_faces": wetted if wetted else None,
        "skew_faces_per_10k": (
            round(float(skew_faces) * 10000.0 / wetted, 2)
            if skew_faces is not None and wetted else None
        ),
        "cells": stats.get("cells"),
        "max_non_ortho": stats.get("max_non_ortho"),
        "max_skewness": stats.get("max_skewness"),
        "mesh_verdict": mesh.get("verdict") if mesh.get("available") else None,
        "mesh_fatal": mesh_fatal_issues(mesh),
        "cap_reached": bool(cap.get("reached")),
    }


def _mesh_entry(case_dir: Path) -> dict[str, Any]:
    try:
        mesh = mesh_quality_report(case_dir)
    except Exception as exc:  # broken case: report, do not guess
        return {"note": f"not evaluable: {exc}"}
    metrics = mesh_metrics(mesh)
    metrics["wall_in_band"] = read_wall_in_band(case_dir)
    metrics["parts"] = read_part_patches(case_dir)
    metrics["run"] = bool(mesh.get("available")) and metrics["stack_fraction"] is not None
    if not metrics["run"]:
        metrics["note"] = "no checkMesh / layer table yet"
    return metrics


def read_wall_in_band(case_dir: Path) -> dict[str, dict[str, float]]:
    """``{patch: {"area": m2, "in_band": fraction}}`` from the case's wall_cells.json, or {}.

    Written in the job by ``benchmarks/cfmesh/wall_cells.py`` when the study sets
    ``"wall_cells": true``. In-band: the first wall cell within 1.5 x the target either way.
    """
    path = case_dir / "meshDiagnostics" / "wall_cells.json"
    if not path.is_file():
        return {}
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: dict[str, dict[str, float]] = {}
    for patch, entry in (report.get("patches") or {}).items():
        area, frac = entry.get("area_m2"), entry.get("in_band_area_fraction")
        if isinstance(area, (int, float)) and area > 0 and isinstance(frac, (int, float)):
            out[patch] = {"area": float(area), "in_band": float(frac)}
    return out


def read_part_patches(case_dir: Path) -> list[str]:
    """Patch names of the case's parts (the STL stems in case_config.json), or [] if unreadable."""
    from rapidfoam.core.caseconfig import read_case_config, stl_files

    try:
        return [Path(name).stem for name in stl_files(read_case_config(case_dir=case_dir))]
    except Exception:  # no or broken case_config: the focused checks then report missing values
        return []


def read_built_y_plus(case_dir: Path) -> dict[str, Any] | None:
    """The y+ target and the y+ the case was generated with, from case_config.json, or None.

    ``built`` is the generator's estimate from its u_tau, not a solved y+; ``clamped`` means the
    first layer was cut to ``maxFaceThicknessRatio`` x the finest surface cell
    (notes/search_standard_r1.md, deviation 1).
    """
    from rapidfoam.core.caseconfig import layer_resolution_from_case

    resolved = layer_resolution_from_case(case_dir)  # {} without a readable case_config: unknown, not a guess
    built = resolved.get("y_plus_effective")
    if not isinstance(built, (int, float)) or isinstance(built, bool):
        return None
    target = resolved.get("y_plus_target")
    return {
        "target": float(target) if isinstance(target, (int, float)) and not isinstance(target, bool) else None,
        "built": round(float(built), 1),
        "clamped": bool(resolved.get("clamped")),
        "fit_applied": bool(resolved.get("fit_applied")),
    }


def built_y_plus_summary(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Range of built y+ over runs (their ``y_plus`` entries) and how many were clamped; None if unknown."""
    known = [r["y_plus"] for r in rows if isinstance(r.get("y_plus"), dict)]
    if not known:
        return None
    built = [v["built"] for v in known]
    targets = sorted({v["target"] for v in known if v.get("target") is not None})
    return {
        "target": targets[0] if len(targets) == 1 else (targets or None),
        "min": min(built),
        "max": max(built),
        "clamped": sum(1 for v in known if v.get("clamped")),
        "cases": len(known),
    }


def _fmt_y_plus(summary: dict[str, Any] | None) -> str:
    """``30: 9-23 (8/10 clamped)``; ``-`` when unknown."""
    if not summary:
        return "-"
    target = summary["target"]
    head = f"{target:g}" if isinstance(target, float) else ("/".join(f"{t:g}" for t in target) if target else "?")
    low, high = f"{summary['min']:.0f}", f"{summary['max']:.0f}"
    span = low if low == high else f"{low}-{high}"
    return f"{head}: {span} ({summary['clamped']}/{summary['cases']} clamped)"


def resolve_patches(row: dict[str, Any], spec: Any) -> list[str]:
    """A threshold's patch list for one row: ``"parts"`` means the row's own STL parts."""
    if spec == PARTS:
        return list(row.get("parts") or [])
    return list(spec or [])


def group_in_band(row: dict[str, Any], patches: list[str]) -> float | None:
    """Area-weighted in-band fraction over ``patches``; None if any of them is missing."""
    wall = row.get("wall_in_band") or {}
    if not patches or any(p not in wall for p in patches):
        return None
    area = sum(wall[p]["area"] for p in patches)
    return sum(wall[p]["in_band"] * wall[p]["area"] for p in patches) / area if area > 0 else None


def group_layers(row: dict[str, Any], patches: list[str]) -> float | None:
    """Face-weighted average layers (snappy's table) over ``patches``; None if any is missing."""
    table = row.get("patch_layers") or {}
    if not patches or any(p not in table for p in patches):
        return None
    faces = sum(table[p]["faces"] for p in patches)
    return sum(table[p]["layers"] * table[p]["faces"] for p in patches) / faces if faces > 0 else None


def _variant_entry(study: dict[str, Any], variant: dict[str, Any], cases_root: Path) -> dict[str, Any]:
    case_dir = cases_root / variant_case_name(study["name"], variant["name"])
    entry: dict[str, Any] = {
        "name": variant["name"],
        "label": variant.get("label", variant["name"]),
        "position": variant.get("position"),
        "case_dir": (case_dir.relative_to(REPO_ROOT) if case_dir.is_relative_to(REPO_ROOT) else case_dir).as_posix(),
        "run": False,
    }
    if variant.get("compare_to") is not None:
        entry["compare_to"] = variant["compare_to"]
    if not case_dir.is_dir():
        entry["note"] = "case not generated"
        return entry
    if study.get("kind") == "mesh":
        entry.update(_mesh_entry(case_dir))
        return entry
    try:
        res = evaluate_benchmark(study["benchmark"], case_dir)
    except Exception as exc:  # unfinished or broken case: report, do not guess
        entry["note"] = f"not evaluable: {exc}"
        return entry
    entry.update({
        "run": res.get("cd_sim") is not None or res.get("cl_sim") is not None,
        "cd": res.get("cd_sim"),
        "cl": res.get("cl_sim"),
        "cd_ref": res.get("cd_ref"),
        "cl_ref": res.get("cl_ref"),
        "cd_ok": res.get("cd_ok"),
        "cl_ok": res.get("cl_ok"),
        "passed": res.get("passed"),
        "usable": res.get("usable"),
        "status": res.get("status"),
        "cells": res.get("mesh_cells"),
        "hours": _read_clock_hours(case_dir),
        "mesh_verdict": res.get("mesh_verdict"),
        "mesh_fatal": res.get("mesh_fatal") or [],
    })
    return entry


def _unusable_reason(row: dict[str, Any]) -> str:
    """Short reason a run is not usable, for the verdict column."""
    fatal = [str(f) for f in row.get("mesh_fatal") or []]
    if any(f.startswith("mesh truncated") for f in fatal):
        return "mesh truncated"
    if fatal:
        return "mesh"
    status = row.get("status")
    return status if status and status != "converged" else "unusable"


def _fatal_kind(issue: str) -> str:
    """'extreme skewness (15.4 > 6)' -> 'extreme skewness', so values may differ."""
    return str(issue).split("(")[0].split(":")[0].strip()


def _judge_mesh_screen(rows: list[dict[str, Any]], th: dict[str, Any]) -> None:
    """Score each candidate against its control with the study's fixed thresholds (in place).

    PASS needs a gain - a layer gain (stack fraction up by ``stack_fraction_gain_pts`` points,
    or first-layer coverage up by ``first_layer_gain_pts``), or for a skewness screen a worst
    face at or below ``max_skewness_at_most`` - and no harm: no new kind of fatal
    issue, no refinement cap, a mesh verdict no worse than the control's, and cells up by
    no more than ``max_cells_increase_pct``.
    """
    by_name = {row["name"]: row for row in rows}
    for row in rows:
        target = row.get("compare_to")
        if target is None:
            row["verdict"] = "control" if row.get("run") else "not run"
            continue
        control = by_name.get(target) or {}
        if not row.get("run") or not control.get("run"):
            row["verdict"] = "not run" if not row.get("run") else "control not run"
            continue
        stack_gain = (row["stack_fraction"] - control["stack_fraction"]) * 100.0
        row["stack_gain_pts"] = round(stack_gain, 2)
        first_gain = None
        if row.get("first_layer") is not None and control.get("first_layer") is not None:
            first_gain = (row["first_layer"] - control["first_layer"]) * 100.0
            row["first_layer_gain_pts"] = round(first_gain, 2)
        row["cells_change_pct"] = _pct(row.get("cells"), control.get("cells"))

        harms: list[str] = []
        new_fatal = sorted(
            {_fatal_kind(f) for f in row.get("mesh_fatal") or []}
            - {_fatal_kind(f) for f in control.get("mesh_fatal") or []}
        )
        if new_fatal:
            harms.append("new fatal: " + ", ".join(new_fatal))
        if row.get("cap_reached"):
            harms.append("cap reached")
        verdicts = (row.get("mesh_verdict"), control.get("mesh_verdict"))
        if all(v in _VERDICT_ORDER for v in verdicts) and (
            _VERDICT_ORDER.index(verdicts[0]) > _VERDICT_ORDER.index(verdicts[1])
        ):
            harms.append(f"verdict {verdicts[1]} -> {verdicts[0]}")
        cell_limit = th.get("max_cells_increase_pct")
        if cell_limit is not None and row["cells_change_pct"] is not None and row["cells_change_pct"] > cell_limit:
            harms.append(f"cells +{row['cells_change_pct']:.0f}%")

        # Focused screen: judge named patches (e.g. the endplate) and guard others (e.g. the wing).
        # "parts" resolves against the candidate's own case; the control must have the same parts.
        guard = resolve_patches(row, th.get("guard_patches"))
        drop_limit = th.get("guard_in_band_drop_pts")
        if drop_limit is not None and th.get("guard_each_patch"):
            # Each guarded patch on its own, so a small part cannot hide behind a large one.
            changes: dict[str, float] = {}
            missing_guard = [p for p in guard if group_in_band(row, [p]) is None
                             or group_in_band(control, [p]) is None]
            if not guard or missing_guard:
                harms.append("guard in-band missing" + (f" ({', '.join(missing_guard)})" if missing_guard else ""))
            else:
                for p in guard:
                    changes[p] = round((group_in_band(row, [p]) - group_in_band(control, [p])) * 100.0, 2)
                row["guard_in_band_change_pts"] = changes
                for p, change in changes.items():
                    if -change > float(drop_limit) + 1e-9:
                        harms.append(f"guard in-band {p} {change:+.1f} pts")
        elif drop_limit is not None:
            ours, theirs = group_in_band(row, guard), group_in_band(control, guard)
            if ours is None or theirs is None:
                harms.append("guard in-band missing")
            else:
                row["guard_in_band_change_pts"] = round((ours - theirs) * 100.0, 2)
                if (theirs - ours) * 100.0 > float(drop_limit) + 1e-9:
                    harms.append(f"guard in-band {row['guard_in_band_change_pts']:+.1f} pts")

        focus = resolve_patches(row, th.get("focus_patches"))
        focus_gains: list[bool] = []
        if th.get("focus_any_patch_gain_pts") is not None:
            per_patch = {}
            for p in focus:
                ours, theirs = group_in_band(row, [p]), group_in_band(control, [p])
                if ours is not None and theirs is not None:
                    per_patch[p] = round((ours - theirs) * 100.0, 2)
            if per_patch:
                best = max(per_patch, key=per_patch.get)
                row["focus_best_patch_gain"] = {"patch": best, "pts": per_patch[best]}
            focus_gains.append(
                bool(per_patch) and max(per_patch.values()) >= float(th["focus_any_patch_gain_pts"]) - 1e-9
            )
        if th.get("focus_in_band_gain_pts") is not None:
            ours, theirs = group_in_band(row, focus), group_in_band(control, focus)
            if ours is not None and theirs is not None:
                row["focus_in_band_gain_pts"] = round((ours - theirs) * 100.0, 2)
                focus_gains.append((ours - theirs) * 100.0 >= float(th["focus_in_band_gain_pts"]) - 1e-9)
            else:
                focus_gains.append(False)  # a missing value is not a gain
        if th.get("focus_layers_gain") is not None:
            ours, theirs = group_layers(row, focus), group_layers(control, focus)
            if ours is not None and theirs is not None:
                row["focus_layers_gain"] = round(ours - theirs, 3)
                focus_gains.append(ours - theirs >= float(th["focus_layers_gain"]) - 1e-9)
            else:
                focus_gains.append(False)

        gains = list(focus_gains)
        if th.get("stack_fraction_gain_pts") is not None:
            gains.append(stack_gain >= float(th["stack_fraction_gain_pts"]))
        if th.get("first_layer_gain_pts") is not None and first_gain is not None:
            gains.append(first_gain >= float(th["first_layer_gain_pts"]))
        skew_limit = th.get("max_skewness_at_most")
        if skew_limit is not None:
            # A skewness screen: the gain is bringing the worst face under the limit.
            skew = row.get("max_skewness")
            gains.append(isinstance(skew, (int, float)) and skew <= float(skew_limit))
        improved = any(gains)
        if improved:
            missing: list[str] = []
        elif skew_limit is not None:
            missing = [f"max skewness {_fmt(row.get('max_skewness'), '.1f')} > {float(skew_limit):g}"]
        elif focus_gains:
            missing = ["no gain on " + ", ".join(focus)]
        else:
            missing = ["no layer gain"]
        reasons = harms + missing
        row["improved"] = improved
        row["harmed"] = bool(harms)
        row["verdict"] = "PASS" if not reasons else "FAIL (" + "; ".join(reasons) + ")"


_STATUS_ORDER = ["converged", "completed", "incomplete", "diverged"]  # best first


def _judge_controlled_solves(rows: list[dict[str, Any]], th: dict[str, Any]) -> None:
    """Score full-solve candidates against their control's error to the reference (in place).

    Errors are signed % of the benchmark reference; a gain is a drop in |error|, in points.
    PASS needs |C_L error| down by at least ``cl_err_gain_pts`` and |C_D error| up by no more
    than ``cd_err_loss_pts``, on a run that is usable (and whose control is usable too).

    The trade-off rule (any of these keys, each checked only when set):

    - ``net_gain_pts``: the weighted change ``cl_weight * dCL + (1 - cl_weight) * dCD`` (in |error|
      points, negative = better) must be at most ``-net_gain_pts``; with no lift reference it is the
      drag change alone.
    - ``max_loss_pts``: neither coefficient's |error| may grow by more than this.
    - ``max_cells_increase_pct``: the candidate's cells against its control's.
    - ``require_converged``: both runs must have status "converged".
    - ``status_no_worse``: the candidate's run status may be no worse than its control's
      (converged, completed, incomplete, diverged), for cases whose control does not converge.
    - ``shared_mesh_fatal_ok``: runs whose only usability problem is a fatal mesh issue the control
      shares (same kinds) are still judged, for a do-no-harm check on a case that is known to be
      unusable for another reason; the verdict says so.
    """
    by_name = {row["name"]: row for row in rows}
    for row in rows:
        target = row.get("compare_to")
        if target is None:
            row["verdict"] = "control" if row.get("run") else "not run"
            continue
        control = by_name.get(target) or {}
        if not row.get("run") or not control.get("run"):
            row["verdict"] = "not run" if not row.get("run") else "control not run"
            continue
        for coeff in ("cd", "cl"):
            row[f"{coeff}_vs_control_pct"] = _pct(row.get(coeff), control.get(coeff))
            err, ctrl_err = row.get(f"{coeff}_vs_ref_pct"), control.get(f"{coeff}_vs_ref_pct")
            row[f"{coeff}_err_change_pts"] = (
                round(abs(err) - abs(ctrl_err), 2) if err is not None and ctrl_err is not None else None
            )
        reasons: list[str] = []
        notes: list[str] = []
        shared = th.get("shared_mesh_fatal_ok") and _only_shared_mesh_fatal(row, control)
        if shared:
            notes.append("mesh issue shared with control")
        elif row.get("usable") is False:
            reasons.append(_unusable_reason(row))
        elif control.get("usable") is False:
            reasons.append("control not usable")
        if th.get("require_converged"):
            for who, r in (("", row), ("control ", control)):
                if r.get("status") != "converged":
                    reasons.append(f"{who}{r.get('status') or 'unconverged'}")
        if th.get("status_no_worse"):
            ranks = [_STATUS_ORDER.index(r.get("status")) if r.get("status") in _STATUS_ORDER
                     else len(_STATUS_ORDER) for r in (row, control)]
            if ranks[0] > ranks[1]:
                reasons.append(f"status {control.get('status')} -> {row.get('status')}")
        cl_change, cd_change = row.get("cl_err_change_pts"), row.get("cd_err_change_pts")
        gain = th.get("cl_err_gain_pts")
        if gain is not None and (cl_change is None or cl_change > -float(gain)):
            reasons.append("C_L error " + ("unknown" if cl_change is None else f"{cl_change:+.1f} pts"))
        loss = th.get("cd_err_loss_pts")
        if loss is not None and cd_change is not None and cd_change > float(loss):
            reasons.append(f"C_D error {cd_change:+.1f} pts")
        net_gain = th.get("net_gain_pts")
        if net_gain is not None:
            net = _net_err_change(cl_change, cd_change, float(th.get("cl_weight", 0.5)))
            row["net_err_change_pts"] = None if net is None else round(net, 2)
            if net is None or net > -float(net_gain):
                reasons.append("net error " + ("unknown" if net is None else f"{net:+.1f} pts"))
        max_loss = th.get("max_loss_pts")
        if max_loss is not None:
            for coeff, change in (("C_L", cl_change), ("C_D", cd_change)):
                if change is not None and change > float(max_loss):
                    reasons.append(f"{coeff} error {change:+.1f} pts")
        cell_limit = th.get("max_cells_increase_pct")
        if cell_limit is not None:
            row["cells_change_pct"] = _pct(row.get("cells"), control.get("cells"))
            if row["cells_change_pct"] is not None and row["cells_change_pct"] > float(cell_limit):
                reasons.append(f"cells {row['cells_change_pct']:+.0f}%")
        if reasons:
            row["verdict"] = "FAIL (" + "; ".join(dict.fromkeys(reasons + notes)) + ")"
        else:
            row["verdict"] = "PASS" + (f" ({'; '.join(notes)})" if notes else "")


def _net_err_change(cl_change: float | None, cd_change: float | None, cl_weight: float) -> float | None:
    """Weighted |error| change in points; the drag change alone when lift is not scored."""
    if cd_change is None:
        return None
    if cl_change is None:
        return cd_change
    return cl_weight * cl_change + (1.0 - cl_weight) * cd_change


def _only_shared_mesh_fatal(row: dict[str, Any], control: dict[str, Any]) -> bool:
    """Both runs unusable only for the same kinds of fatal mesh issue, and neither diverged.

    "mesh truncated" is never shared: a truncated mesh is not the mesh the settings describe.
    """
    kinds = [{_fatal_kind(f) for f in r.get("mesh_fatal") or []} for r in (row, control)]
    if not kinds[0] or kinds[0] != kinds[1] or any(k.startswith("mesh truncated") for k in kinds[0]):
        return False
    return all(r.get("status") not in (None, "diverged", "no_data") and r.get("cd") is not None
               for r in (row, control))


def summarise(study: dict[str, Any], baseline: dict[str, Any], variants: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare variants with the baseline and apply the study's thresholds.

    Pure function of the numbers, so it is testable without OpenFOAM output.
    """
    th = study.get("thresholds", {})
    rows = []
    for entry in [baseline] + variants:
        row = dict(entry)
        for coeff in ("cd", "cl"):
            row[f"{coeff}_vs_ref_pct"] = _pct(entry.get(coeff), entry.get(f"{coeff}_ref"))
            row[f"{coeff}_vs_baseline_pct"] = (
                None if entry is baseline else _pct(entry.get(coeff), baseline.get(coeff))
            )
        rows.append(row)

    report: dict[str, Any] = {
        "study": study["name"],
        "stage": study.get("stage"),
        "kind": study["kind"],
        "benchmark": study["benchmark"],
        "question": study["question"],
        "decision": study["decision"],
        "thresholds": th,
        "rows": rows,
    }

    if study["kind"] == "presets":
        preset_rows = rows if baseline.get("run") else rows[1:]
        report["rows"] = preset_rows
        for row in preset_rows:
            if not row.get("run"):
                row["verdict"] = "not run"
                continue
            if row.get("passed"):
                status = row.get("status")
                row["verdict"] = "PASS" if status == "converged" else f"PASS ({status or 'unconverged'})"
            else:
                reasons: list[str] = []
                if row.get("usable") is False:
                    reasons.append(_unusable_reason(row))
                if row.get("cd_ok") is False:
                    reasons.append("Cd")
                if row.get("cl_ok") is False:
                    reasons.append("Cl")
                row["verdict"] = "FAIL" + (f" ({', '.join(reasons)})" if reasons else "")
        return report

    if study["kind"] == "mesh":
        report["rows"] = rows[1:]  # a screen has no recorded baseline: each candidate has its control
        _judge_mesh_screen(report["rows"], th)
        return report

    if study["kind"] == "variants" and any(r.get("compare_to") is not None for r in rows[1:]):
        report["rows"] = rows[1:]  # each candidate is judged against its own control, not the recorded run
        _judge_controlled_solves(report["rows"], th)
        return report

    if study["kind"] == "variants":
        for row in rows[1:]:
            if not row.get("run"):
                row["verdict"] = "not run"
                continue
            checks = []
            for coeff in ("cd", "cl"):
                limit = th.get(f"{coeff}_pct")
                delta = row.get(f"{coeff}_vs_baseline_pct")
                if limit is not None and delta is not None:
                    checks.append(abs(delta) <= float(limit))
            row["verdict"] = ("within thresholds" if all(checks) else "outside thresholds") if checks else "no data"
        return report

    # Grid study: order coarse -> fine; need all three levels for Richardson.
    ladder = sorted((r for r in rows if r.get("position") is not None), key=lambda r: r["position"])
    report["ladder"] = [r["name"] for r in ladder]
    r_ratio = float(study["refinement_ratio"])
    grid: dict[str, Any] = {}
    complete = len(ladder) >= 3 and all(r.get("run") for r in ladder[-3:])
    for coeff in ("cd", "cl"):
        vals = [r.get(coeff) for r in ladder[-3:]]
        if not complete or any(v is None for v in vals):
            grid[coeff] = {"available": False}
            continue
        coarse, medium, fine = (float(v) for v in vals)
        p = _richardson_p(coarse, medium, fine, r_ratio)
        monotonic = (medium - coarse) * (fine - medium) > 0
        gci = _gci_pct(medium, fine, r_ratio, p) if (p is not None and monotonic) else None
        limit = th.get(f"gci_{coeff}_pct")
        entry = {
            "available": True,
            "values": [coarse, medium, fine],
            "observed_order": round(p, 3) if p is not None else None,
            "monotonic": monotonic,
            "gci_fine_pct": gci,
            "medium_fine_change_pct": round(_pct(fine, medium), 3),
        }
        if limit is not None:
            entry["gci_limit_pct"] = limit
            entry["converged"] = bool(monotonic and gci is not None and gci <= float(limit))
        grid[coeff] = entry
    report["grid"] = grid
    return report


def evaluate_study(name: str, *, cases_root: Path | None = None) -> dict[str, Any]:
    study = load_study(name)
    root = cases_root or (REPO_ROOT / "cases")
    baseline = _baseline_entry(study)
    variants = [_variant_entry(study, v, root) for v in study["variants"]]
    report = summarise(study, baseline, variants)
    report["recorded_utc"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    report["provenance"] = evaluator_provenance(root)
    return report


def _fmt(value: Any, spec: str = ".4f", suffix: str = "") -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:{spec}}{suffix}"
    return f"{value}{suffix}"


def print_report(report: dict[str, Any]) -> None:
    stage_tag = f"stage {report['stage']}, " if report.get("stage") else ""
    print(f"\n{report['study']} ({stage_tag}{report['kind']}, benchmark {report['benchmark']})")
    print(f"  Question: {report['question']}")
    if report["kind"] == "presets":
        print(
            f"  {'variant':<14} {'Cd':>8} {'errCd':>8} {'Cl':>8} {'errCl':>8} "
            f"{'cells':>11} {'hrs':>6}  status / verdict"
        )
        for row in report["rows"]:
            print(
                f"  {row['name']:<14} {_fmt(row.get('cd')):>8} {_fmt(row.get('cd_vs_ref_pct'), '+.1f', '%'):>8} "
                f"{_fmt(row.get('cl')):>8} {_fmt(row.get('cl_vs_ref_pct'), '+.1f', '%'):>8} "
                f"{_fmt(row.get('cells')):>11} {_fmt(row.get('hours'), '.2f'):>6}  "
                f"{row.get('status') or row.get('note') or '—'}"
                + (f" / {row['verdict']}" if row.get("verdict") else "")
            )
    elif report["kind"] == "mesh":
        print(
            f"  {'variant':<22} {'stack':>6} {'Δpts':>6} {'1st':>6} {'Δpts':>6} "
            f"{'cells':>11} {'Δcells':>7} {'skew':>6} {'verdict':>9}  screen"
        )
        for row in report["rows"]:
            print(
                f"  {row['name']:<22} {_fmt(row.get('stack_fraction'), '.3f'):>6} "
                f"{_fmt(row.get('stack_gain_pts'), '+.1f'):>6} {_fmt(row.get('first_layer'), '.3f'):>6} "
                f"{_fmt(row.get('first_layer_gain_pts'), '+.1f'):>6} {_fmt(row.get('cells')):>11} "
                f"{_fmt(row.get('cells_change_pct'), '+.0f', '%'):>7} {_fmt(row.get('max_skewness'), '.1f'):>6} "
                f"{_fmt(row.get('mesh_verdict')):>9}  {row.get('verdict') or row.get('note') or '—'}"
            )
            th = report.get("thresholds") or {}
            if th.get("focus_patches") or th.get("guard_patches"):
                focus = resolve_patches(row, th.get("focus_patches"))
                guard = resolve_patches(row, th.get("guard_patches"))
                guard_change = row.get("guard_in_band_change_pts")
                if isinstance(guard_change, dict):  # guard_each_patch: one change per patch
                    guard_text = ", ".join(f"{p} {v:+.1f}" for p, v in guard_change.items()) + " pts"
                else:
                    guard_text = f"{_fmt(guard_change, '+.1f')} pts"
                best = row.get("focus_best_patch_gain") or {}
                best_text = f"; best part {best['patch']} {best['pts']:+.1f} pts" if best else ""
                print(
                    f"  {'':<22} focus {','.join(focus)}: in-band {_fmt(group_in_band(row, focus), '.3f')} "
                    f"({_fmt(row.get('focus_in_band_gain_pts'), '+.1f')} pts{best_text}), layers "
                    f"{_fmt(group_layers(row, focus), '.2f')} ({_fmt(row.get('focus_layers_gain'), '+.2f')}); "
                    f"guard {','.join(guard)}: in-band {_fmt(group_in_band(row, guard), '.3f')} ({guard_text})"
                )
    elif any(r.get("compare_to") is not None for r in report["rows"]):
        print(
            f"  {'variant':<22} {'Cd':>8} {'errCd':>7} {'Δpts':>6} {'Cl':>8} {'errCl':>7} {'Δpts':>6} "
            f"{'cells':>11} {'hrs':>6}  status / verdict"
        )
        for row in report["rows"]:
            print(
                f"  {row['name']:<22} {_fmt(row.get('cd')):>8} {_fmt(row.get('cd_vs_ref_pct'), '+.1f', '%'):>7} "
                f"{_fmt(row.get('cd_err_change_pts'), '+.1f'):>6} {_fmt(row.get('cl')):>8} "
                f"{_fmt(row.get('cl_vs_ref_pct'), '+.1f', '%'):>7} {_fmt(row.get('cl_err_change_pts'), '+.1f'):>6} "
                f"{_fmt(row.get('cells')):>11} {_fmt(row.get('hours'), '.2f'):>6}  "
                + (f"net {row['net_err_change_pts']:+.1f} pts / " if row.get("net_err_change_pts") is not None else "")
                + f"{row.get('status') or row.get('note') or '—'}"
                + (f" / {row['verdict']}" if row.get("verdict") else "")
            )
    else:
        print(f"  {'variant':<18} {'Cd':>8} {'ΔCd':>8} {'Cl':>8} {'ΔCl':>8} {'cells':>11}  status / verdict")
        for row in report["rows"]:
            print(
                f"  {row['name']:<18} {_fmt(row.get('cd')):>8} {_fmt(row.get('cd_vs_baseline_pct'), '+.2f', '%'):>8} "
                f"{_fmt(row.get('cl')):>8} {_fmt(row.get('cl_vs_baseline_pct'), '+.2f', '%'):>8} "
                f"{_fmt(row.get('cells')):>11}  {row.get('status') or row.get('note') or '—'}"
                + (f" / {row['verdict']}" if row.get("verdict") else "")
            )
    for coeff, g in (report.get("grid") or {}).items():
        if not g.get("available"):
            print(f"  {coeff.upper()}: grid metrics need all three levels")
            continue
        print(
            f"  {coeff.upper()}: observed order {_fmt(g['observed_order'], '.2f')}, monotonic {g['monotonic']}, "
            f"GCI(fine) {_fmt(g['gci_fine_pct'], '.2f', '%')}, "
            f"medium→fine {_fmt(g['medium_fine_change_pct'], '+.2f', '%')}"
            + (f", converged (limit {g['gci_limit_pct']} %): {g['converged']}" if "converged" in g else "")
        )
    print(f"  Decision rule: {report['decision']}")


# --------------------------------------------------------------------------------------
# Preset search (benchmarks/README-history.md section 10): many settings at once, many benchmarks
# --------------------------------------------------------------------------------------

# "reference": generated, run and reported with every combination, never scored or gated
# (a published cost reference such as OpenFOAM's motorBike, mesh_setting_from_zero.md section 4).
SEARCH_ROLES = ("tuning", "heldback", "budget", "reference")
_SEARCH_RESERVED = ("case_name", "parallel", "fidelity")
_SEARCH_THRESHOLDS = ("cl_weight", "tie_pts")


def _set_dotted(target: dict[str, Any], dotted: str, value: Any) -> None:
    """``_set_dotted(d, "mesh_params.cells_per_length", 24)`` -> ``d["mesh_params"]["cells_per_length"] = 24``."""
    keys = dotted.split(".")
    node = target
    for key in keys[:-1]:
        node = node.setdefault(key, {})
    node[keys[-1]] = json.loads(json.dumps(value))


def _space_size(space: list[dict[str, Any]]) -> int:
    size = 1
    for param in space:
        size *= len(param["values"])
    return size


def latin_sample(space: list[dict[str, Any]], n: int, seed: int) -> list[dict[str, Any]]:
    """``n`` combinations of the space's discrete values, a Latin hypercube over lists.

    Every value of a setting appears ``n // k`` or ``n // k + 1`` times (``k`` values),
    and the columns are shuffled independently, so the sample is balanced per setting
    and spread over their combinations. Deterministic for a given ``seed``; repeated
    combinations are re-drawn (the space must hold at least ``n`` combinations).
    """
    if n > _space_size(space):
        raise ValueError(f"the space holds only {_space_size(space)} combinations, fewer than {n}")
    rng = random.Random(seed)
    for _attempt in range(1000):
        columns = []
        for param in space:
            values = param["values"]
            column = [values[i % len(values)] for i in range(n)]
            rng.shuffle(column)
            columns.append(column)
        combos = [{p["key"]: columns[j][i] for j, p in enumerate(space)} for i in range(n)]
        keys = {json.dumps(c, sort_keys=True) for c in combos}
        if len(keys) == n:
            return combos
    raise ValueError("could not draw distinct combinations; widen the space or lower n_samples")


def load_design(study: dict[str, Any], root: Path = STUDIES_DIR) -> dict[str, Any]:
    """The design file a study's ``design`` names (a path relative to the study folder).

    Written by ``benchmarks/preset_space.py pool``: its ``design`` list holds one entry per
    point, each with the ``settings`` (dotted config keys) the point is generated with.
    """
    path = root / str(study["design"])
    return json.loads(path.read_text(encoding="utf-8"))


def searched_keys(study: dict[str, Any]) -> set[str]:
    """Dotted keys the study's combinations set: its ``space`` keys or every key of its design."""
    if study.get("design"):
        return {key for entry in load_design(study)["design"] for key in entry["settings"]}
    return {str(p.get("key")) for p in study.get("space") or [] if isinstance(p, dict)}


def search_combos(study: dict[str, Any]) -> list[dict[str, Any]]:
    """The study's combinations: ``c00`` (the preset as shipped, if asked), the sample, then
    any ``fixed_combos`` (named reference combinations chosen before the round, run and scored
    like the rest; they do not change the sample).

    The sample is a Latin hypercube over the ``space`` lists, or, when the study names a
    ``design`` file, that design's points in their order.
    """
    combos: list[dict[str, Any]] = []
    if study.get("include_preset", True):
        combos.append({"name": "c00", "settings": {}})
    first = len(combos)
    if study.get("design"):
        # Design points are numbered from c01 even without the preset: c00 has always meant the preset.
        first = 1
        sample = [dict(entry["settings"]) for entry in load_design(study)["design"]]
    else:
        sample = latin_sample(study["space"], int(study["n_samples"]), int(study["seed"]))
    for i, settings in enumerate(sample):
        combos.append({"name": f"c{first + i:02d}", "settings": settings})
    for fixed in study.get("fixed_combos") or []:
        combos.append({"name": fixed["name"], "settings": dict(fixed["settings"])})
    return combos


def search_case_name(study_name: str, combo_name: str, benchmark: str) -> str:
    return f"sens_{study_name}_{combo_name}_{benchmark}"


def search_case_layers(study: dict[str, Any], case: dict[str, Any], combo: dict[str, Any]) -> list[dict[str, Any]]:
    """The overrides one search case is generated with, merged in this order.

    The study's ``common_overrides`` (the preset, benchmark-specific mesh settings
    removed), then the case's own (its benchmark-specific removals, wall time), then
    the study's ``fixed_overrides`` (values held fixed across the study, so neither the
    benchmark nor the preset table can change them), then the combination's settings,
    then the case name and core count.
    """
    layers: list[dict[str, Any]] = []
    common = json.loads(json.dumps(study.get("common_overrides") or {}))
    common["fidelity"] = study["preset"]
    layers.append(common)
    if case.get("overrides"):
        layers.append(json.loads(json.dumps(case["overrides"])))
    if study.get("fixed_overrides"):
        layers.append(json.loads(json.dumps(study["fixed_overrides"])))
    settings: dict[str, Any] = {}
    for dotted, value in combo["settings"].items():
        _set_dotted(settings, dotted, value)
    if settings:
        layers.append(settings)
    own: dict[str, Any] = {"case_name": search_case_name(study["name"], combo["name"], case["benchmark"])}
    if case.get("n_procs"):
        own["parallel"] = {"n_procs": int(case["n_procs"])}
    layers.append(own)
    return layers


# Config sections a ``strip_benchmark_mesh`` study must set itself: a benchmark's
# own values here (tuned wake factors, cell sizes, layer stacks) would otherwise
# override the searched preset. Set-up keys elsewhere (snap.multiRegionFeatureSnap,
# wheels) stay with the benchmark.
STUDY_MESH_SECTIONS = ("mesh_params", "layers", "mesh_regions", "mesh_quality")


def unstripped_benchmark_keys(study: dict[str, Any], case: dict[str, Any]) -> list[str]:
    """``section.key`` mesh settings the benchmark's config still carries into the study.

    A key counts as stripped when the study's ``common_overrides`` or the case's own
    ``overrides`` delete it (``null``) or set it, or when the search space sets it.
    """
    _ref, cfg, _dir = load_benchmark_spec(case["benchmark"])
    merged = cfg
    for layer in (study.get("common_overrides"), case.get("overrides")):
        if isinstance(layer, dict) and layer:
            merged = merge_config(merged, layer)
    searched = searched_keys(study)
    left: list[str] = []
    for section in STUDY_MESH_SECTIONS:
        own = cfg.get(section)
        after = merged.get(section)
        if not isinstance(own, dict):
            if own is not None and after == own and section not in searched:
                left.append(section)
            continue
        for key, value in own.items():
            dotted = f"{section}.{key}"
            if dotted in searched or any(s.startswith(dotted + ".") for s in searched):
                continue
            if isinstance(after, dict) and key in after and after[key] == value:
                left.append(dotted)
    return left


def _same_value(want: Any, got: Any) -> bool:
    if isinstance(want, bool) or isinstance(got, bool):
        return want is got
    if isinstance(want, (int, float)) and isinstance(got, (int, float)):
        # base_cell_size is written rounded to 0.1 mm, so allow 5e-5 absolute.
        return abs(float(want) - float(got)) <= max(5e-5, 1e-6 * abs(float(want)))
    if isinstance(want, (list, tuple)) and isinstance(got, (list, tuple)):
        return len(want) == len(got) and all(_same_value(a, b) for a, b in zip(want, got))
    return want == got


def merged_search_config(study: dict[str, Any], case: dict[str, Any], combo: dict[str, Any]) -> dict[str, Any]:
    """The config one search case is generated from: the benchmark's, with every override layer merged."""
    _ref, cfg, _dir = load_benchmark_spec(case["benchmark"])
    for layer in search_case_layers(study, case, combo):
        if layer:
            cfg = merge_config(cfg, layer)
    return cfg


def read_foam_dict(path: Path) -> dict[str, Any]:
    """An OpenFOAM dictionary file as nested dicts of strings (enough for value checks).

    ``key value...;`` becomes ``{key: "value ..."}`` and ``key { ... }`` a nested dict.
    Comments and ``#`` directives are dropped; a parenthesised list is kept as one string.
    """

    text = Path(path).read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"//[^\n]*", " ", text)
    text = re.sub(r"^\s*#[^\n]*", " ", text, flags=re.M)
    tokens = re.findall(r'"[^"]*"|[{};]|\((?:[^()]|\([^()]*\))*\)|[^\s{};"]+', text)
    root: dict[str, Any] = {}
    stack = [root]
    words: list[str] = []
    for tok in tokens:
        if tok == "{":
            sub: dict[str, Any] = {}
            stack[-1][words[0].strip('"') if words else ""] = sub
            stack.append(sub)
            words = []
        elif tok == "}":
            if len(stack) > 1:
                stack.pop()
            words = []
        elif tok == ";":
            if words:
                stack[-1][words[0].strip('"')] = " ".join(words[1:])
            words = []
        else:
            words.append(tok)
    return root


def _same_foam_value(found: Any, expected: Any) -> bool:
    if isinstance(found, dict):
        return False
    text = str(found).strip()
    if isinstance(expected, bool):
        return text in (("true", "on", "yes") if expected else ("false", "off", "no"))
    if isinstance(expected, (int, float)):
        try:
            return math.isclose(float(text), float(expected), rel_tol=1e-9, abs_tol=0.0)
        except ValueError:
            return False
    return " ".join(text.split()) == " ".join(str(expected).split())


def fixed_values_not_written(case_dir: Path, expect: dict[str, dict[str, Any]] | None) -> list[str]:
    """Values of ``fixed_expect`` that the generated dictionaries do not contain.

    ``expect`` maps a case file (``system/snappyHexMeshDict``) to ``{"a/b/key": value}``
    paths. A ``*`` segment matches every entry at that level: at least one match must
    hold the value, and no match may hold a different value of the same kind (ending in
    ``WallFunction`` when the value does), which checks every wall's wall function.
    """
    problems: list[str] = []
    for rel, paths in (expect or {}).items():
        path = Path(case_dir) / rel
        if not path.is_file():
            problems.append(f"{rel}: file not written")
            continue
        doc = read_foam_dict(path)
        for dotted, value in paths.items():
            nodes: list[Any] = [doc]
            for part in dotted.split("/"):
                nxt: list[Any] = []
                for node in nodes:
                    if isinstance(node, dict):
                        nxt += list(node.values()) if part == "*" else ([node[part]] if part in node else [])
                nodes = nxt
            if not nodes:
                problems.append(f"{rel}: {dotted} missing (expected {value!r})")
                continue
            if "*" not in dotted.split("/"):
                if not _same_foam_value(nodes[0], value):
                    problems.append(f"{rel}: {dotted} is {nodes[0]!r}, expected {value!r}")
                continue
            kind = "WallFunction" if str(value).endswith("WallFunction") else None
            wrong = sorted({str(n) for n in nodes if kind and str(n).endswith(kind) and not _same_foam_value(n, value)})
            if wrong or not any(_same_foam_value(n, value) for n in nodes):
                problems.append(f"{rel}: {dotted} has {sorted({str(n) for n in nodes})}, expected {value!r}")
    return problems


def settings_not_applied(cfg: dict[str, Any], settings: dict[str, Any]) -> list[str]:
    """Searched settings whose value in the case's merged input config differs.

    Empty when every ``section.key`` the combination set survives the merge with the
    benchmark's config and the study's overrides. Checked on the input, not on the
    generated ``case_config.json``: the snapshot keeps derived values only (for example
    ``base_cell_size`` instead of ``cells_per_length``, the wake level inside
    ``refinement_regions``), while which value wins is settled by the merge.
    """
    problems: list[str] = []
    for dotted, want in settings.items():
        node: Any = cfg
        for part in dotted.split("."):
            node = node.get(part) if isinstance(node, dict) else None
        if not _same_value(want, node):
            problems.append(f"{dotted}: asked {want!r}, case has {node!r}")
    return problems


def check_search(study: dict[str, Any]) -> list[str]:
    """Problems with a ``search`` study (empty when valid)."""
    problems: list[str] = []
    if study.get("preset") not in _FIDELITIES:
        problems.append(f"preset must be one of {_FIDELITIES}")
    th = study.get("thresholds") if isinstance(study.get("thresholds"), dict) else {}
    for key in _SEARCH_THRESHOLDS:
        if not isinstance(th.get(key), (int, float)) or isinstance(th.get(key), bool):
            problems.append(f"thresholds.{key} is required")
    if isinstance(th.get("cl_weight"), (int, float)) and not 0.0 <= th["cl_weight"] <= 1.0:
        problems.append("thresholds.cl_weight must be between 0 and 1")
    cov = th.get("budget_layer_coverage_min")
    if cov is not None and (not isinstance(cov, (int, float)) or isinstance(cov, bool) or not 0.0 <= cov <= 1.0):
        problems.append("thresholds.budget_layer_coverage_min must be a fraction between 0 and 1")
    if "budget_gate_diverged" in th and not isinstance(th["budget_gate_diverged"], bool):
        problems.append("thresholds.budget_gate_diverged must be true or false")
    compare = th.get("heldback_compare", "overall")
    if compare not in ("overall", "family"):
        problems.append('thresholds.heldback_compare must be "overall" or "family"')
    elif compare == "family":
        tuned_fams = {c.get("family") for c in study.get("cases") or [] if c.get("role", "tuning") == "tuning"}
        for fam in sorted({c.get("family") for c in study.get("cases") or [] if c.get("role") == "heldback"}
                          - tuned_fams, key=str):
            problems.append(f"held-back family {fam!r} has no tuning case to compare with")
    if "common_overrides" in study and not isinstance(study["common_overrides"], dict):
        problems.append("'common_overrides' must be an object")
    if "strip_benchmark_mesh" in study and not isinstance(study["strip_benchmark_mesh"], bool):
        problems.append("strip_benchmark_mesh must be true or false")
    if "fixed_overrides" in study and not isinstance(study["fixed_overrides"], dict):
        problems.append("'fixed_overrides' must be an object")
    expect = study.get("fixed_expect")
    if expect is not None and not (isinstance(expect, dict)
                                   and all(isinstance(v, dict) for v in expect.values())):
        problems.append("'fixed_expect' must map each dictionary file to an object of keyword paths and values")
    known = discover_benchmarks()
    cases = study.get("cases") or []
    if not cases:
        problems.append("at least one case is required")
    seen: set[str] = set()
    for case in cases:
        bench = case.get("benchmark")
        if bench not in known:
            problems.append(f"unknown benchmark {bench!r}")
        if bench in seen:
            problems.append(f"benchmark {bench!r} is listed twice")
        seen.add(bench)
        if case.get("role", "tuning") not in SEARCH_ROLES:
            problems.append(f"case {bench!r}: role must be one of {SEARCH_ROLES}")
        if case.get("role", "tuning") not in ("budget", "reference") and not str(case.get("family", "")).strip():
            problems.append(f"case {bench!r} needs a 'family'")
        if "overrides" in case and not isinstance(case["overrides"], dict):
            problems.append(f"case {bench!r}: 'overrides' must be an object")
        if "score" in case and case["score"] != "lift":
            problems.append(f"case {bench!r}: 'score' must be \"lift\" when given")
        if study.get("strip_benchmark_mesh") and bench in known:
            left = unstripped_benchmark_keys(study, case)
            if left:
                problems.append(f"case {bench!r}: benchmark mesh settings not removed or searched: {', '.join(left)}")
    seen_fixed: set[str] = set()
    for fixed in study.get("fixed_combos") or []:
        name = fixed.get("name") if isinstance(fixed, dict) else None
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9]+", name) or re.fullmatch(r"c\d+", name):
            problems.append(f"fixed combination {name!r}: name must be letters and digits, not c<number>")
        if name in seen_fixed:
            problems.append(f"fixed combination {name!r} is listed twice")
        seen_fixed.add(name)
        settings = fixed.get("settings") if isinstance(fixed, dict) else None
        if not isinstance(settings, dict):
            problems.append(f"fixed combination {name!r}: 'settings' must be an object")
            continue
        for key in settings:
            if not isinstance(key, str) or not key or key.split(".")[0] in _SEARCH_RESERVED:
                problems.append(f"fixed combination {name!r}: setting {key!r} is reserved")
    if not any(c.get("role", "tuning") == "tuning" for c in cases):
        problems.append("at least one tuning case is required")
    if "design" in study:
        return problems + _check_design(study)
    space = study.get("space") or []
    if not space:
        problems.append("'space' needs at least one setting")
    keys = [p.get("key") for p in space]
    if len(set(keys)) != len(keys):
        problems.append("space keys must be unique")
    for param in space:
        key = param.get("key")
        if not isinstance(key, str) or not key or key.split(".")[0] in _SEARCH_RESERVED:
            problems.append(f"space key {key!r} is missing or reserved")
        values = param.get("values")
        if not isinstance(values, list) or not values:
            problems.append(f"space key {key!r} needs a non-empty 'values' list")
        elif len({json.dumps(v, sort_keys=True) for v in values}) != len(values):
            problems.append(f"space key {key!r} repeats a value")
    n = study.get("n_samples")
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        problems.append("n_samples must be a positive integer")
    elif space and all(isinstance(p.get("values"), list) and p["values"] for p in space) and n > _space_size(space):
        problems.append(f"n_samples {n} exceeds the {_space_size(space)} combinations in the space")
    if not isinstance(study.get("seed"), int) or isinstance(study.get("seed"), bool):
        problems.append("seed must be an integer (fixed before running)")
    return problems


def _check_design(study: dict[str, Any]) -> list[str]:
    """Problems with a study's ``design`` file (a design replaces ``space``, ``n_samples`` and ``seed``)."""
    problems = [f"'{key}' cannot be combined with 'design'" for key in ("space", "n_samples", "seed") if key in study]
    if not isinstance(study["design"], str) or not study["design"]:
        return problems + ["'design' must be a path relative to the study folder"]
    try:
        design = load_design(study)
    except (OSError, ValueError) as exc:
        return problems + [f"design {study['design']!r} cannot be read: {exc}"]
    entries = design.get("design") if isinstance(design, dict) else None
    if not isinstance(entries, list) or not entries:
        return problems + [f"design {study['design']!r} has no 'design' points"]
    seen: set[str] = set()
    for i, entry in enumerate(entries):
        settings = entry.get("settings") if isinstance(entry, dict) else None
        if not isinstance(settings, dict) or not settings:
            problems.append(f"design point {i}: 'settings' must be a non-empty object")
            continue
        for key in settings:
            if not isinstance(key, str) or not key or key.split(".")[0] in _SEARCH_RESERVED:
                problems.append(f"design point {i}: setting {key!r} is reserved")
        text = json.dumps(settings, sort_keys=True)
        if text in seen:
            problems.append(f"design point {i} repeats an earlier point")
        seen.add(text)
    return problems


def generate_search(name: str, *, combo: str | None = None, roles: tuple[str, ...] = ("tuning",),
                    dry_run: bool = False, cases_root: Path | None = None,
                    link_stls_over_mb: float | None = 50.0) -> list[Path]:
    """Generate the case of every (combination, case) pair in ``roles`` (or one combination).

    Geometry files larger than ``link_stls_over_mb`` become symlinks to one shared copy
    per benchmark (``<cases>/_shared_<study>/<benchmark>/``, POSIX only), so 31 copies
    of a 500 MB STL do not fill the disk.
    """
    study = load_study(name)
    root = cases_root or (REPO_ROOT / "cases")
    written: list[Path] = []
    for c in search_combos(study):
        if combo and c["name"] != combo:
            continue
        for case in study["cases"]:
            if case.get("role", "tuning") not in roles:
                continue
            case_dir = root / search_case_name(name, c["name"], case["benchmark"])
            if study.get("strip_benchmark_mesh"):
                wrong = settings_not_applied(merged_search_config(study, case, c), c["settings"])
                if wrong:
                    raise RuntimeError(f"{case_dir.name}: searched settings not applied: " + "; ".join(wrong))
            print(f"\n=== {name}: {c['name']} {case['benchmark']} -> {case_dir}")
            out = generate_benchmark_case(
                case["benchmark"], case_dir=case_dir, dry_run=dry_run,
                config_overrides=search_case_layers(study, case, c),
            )
            if out is None:
                continue
            missing = fixed_values_not_written(Path(out), study.get("fixed_expect"))
            if missing:
                raise RuntimeError(f"{case_dir.name}: fixed values not written: " + "; ".join(missing))
            written.append(Path(out))
            if link_stls_over_mb is not None and os.name == "posix":
                _link_large_stls(Path(out), root / f"_shared_{name}" / case["benchmark"], link_stls_over_mb)
    return written


def _link_large_stls(case_dir: Path, shared_dir: Path, over_mb: float) -> None:
    """Replace large triSurface STLs with symlinks to one shared copy per benchmark.

    The first case's file is moved to ``shared_dir`` and linked; later cases link to it
    when their file is byte-identical, and keep their own copy otherwise.
    """
    tri = case_dir / "constant" / "triSurface"
    if not tri.is_dir():
        return
    for stl in tri.glob("*.stl"):
        if stl.is_symlink() or stl.stat().st_size < over_mb * 1e6:
            continue
        shared = shared_dir / stl.name
        if not shared.exists():
            shared_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(stl), str(shared))
        elif not filecmp.cmp(stl, shared, shallow=False):
            continue
        else:
            stl.unlink()
        stl.symlink_to(shared.resolve())


def case_score(row: dict[str, Any], cl_weight: float) -> float | None:
    """Error points of one case (README-history section 10): wings weight |C_L| error, bodies use |C_D|.

    A case the study marks ``"score": "lift"`` (copied to the row as ``score_on``) is
    scored on |C_L| error alone; its drag is still reported.
    """
    cd_err = _pct(row.get("cd"), row.get("cd_ref"))
    cl_err = _pct(row.get("cl"), row.get("cl_ref"))
    if row.get("score_on") == "lift":
        return abs(cl_err) if cl_err is not None else None
    if row.get("cl_ref") is not None:
        if cd_err is None or cl_err is None:
            return None
        return cl_weight * abs(cl_err) + (1.0 - cl_weight) * abs(cd_err)
    return abs(cd_err) if cd_err is not None else None


def _search_gate(row: dict[str, Any]) -> str | None:
    """Why a run fails the README-history section 10 gates, or None when it passes."""
    if not row.get("run"):
        return None
    fatal = [str(f) for f in row.get("mesh_fatal") or []]
    if any(f.startswith("mesh truncated") for f in fatal):
        return "cap reached"
    if fatal:
        return "mesh: " + _fatal_kind(fatal[0])
    if row.get("status") == "diverged":
        return "diverged"
    if row.get("cd") is None and row.get("cl") is None:
        return "no forces"
    # A surface-check defect (``usable`` False with none of the above) is reported in
    # the run's row but is not a README-history section 10 gate: it belongs to the geometry, not the
    # settings, and would remove a whole family from every combination.
    return None


def _family_mean(rows: list[dict[str, Any]]) -> tuple[float | None, dict[str, float]]:
    """Mean of the family means of ``score``; None when any row has no score."""
    families: dict[str, list[float]] = {}
    for row in rows:
        if row.get("score") is None:
            return None, {}
        families.setdefault(row["family"], []).append(row["score"])
    if not families:
        return None, {}
    means = {fam: sum(v) / len(v) for fam, v in families.items()}
    return sum(means.values()) / len(means), means


def score_search(study: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Score every combination and pick the leader (pure: numbers in, report out).

    ``rows`` hold one run each: ``combo``, ``benchmark``, ``family``, ``role``, ``run``,
    ``cd``/``cl`` with ``cd_ref``/``cl_ref``, ``status``, ``usable``, ``mesh_fatal``,
    ``cells``, ``hours``, ``n_procs`` and ``full_model``; optionally ``y_plus``
    (:func:`read_built_y_plus`), summarised per combination but never scored.
    """
    th = study["thresholds"]
    cl_weight = float(th["cl_weight"])
    tie_pts = float(th["tie_pts"])
    tuning_cases = [c["benchmark"] for c in study["cases"] if c.get("role", "tuning") == "tuning"]
    combos_out = []
    for combo in search_combos(study):
        mine = [r for r in rows if r["combo"] == combo["name"]]
        for row in mine:
            row["cd_err_pct"] = _pct(row.get("cd"), row.get("cd_ref"))
            row["cl_err_pct"] = _pct(row.get("cl"), row.get("cl_ref"))
            row["gate"] = _search_gate(row)
            row["score"] = case_score(row, cl_weight) if row.get("run") and row["gate"] is None else None
            if row.get("hours") is not None and row.get("n_procs"):
                row["core_hours"] = round(row["hours"] * row["n_procs"], 2)
        tuning = [r for r in mine if r["role"] == "tuning"]
        done = [r for r in tuning if r.get("run")]
        gates = sorted({f"{r['benchmark']}: {r['gate']}" for r in tuning if r.get("gate")})
        entry: dict[str, Any] = {
            "name": combo["name"],
            "settings": combo["settings"],
            "runs_done": f"{len(done)}/{len(tuning_cases)}",
            "gates_failed": gates,
            "score": None,
            "family_scores": {},
            "core_hours": None,
            "max_cells": max((r["cells"] for r in tuning if isinstance(r.get("cells"), (int, float))), default=None),
            # Reported, not scored: the y+ each tuning case was built with (the label can be clamped).
            "y_plus_built": built_y_plus_summary(tuning),
        }
        if not gates and len(done) == len(tuning_cases):
            score, fams = _family_mean(tuning)
            entry["score"] = round(score, 2) if score is not None else None
            entry["family_scores"] = {k: round(v, 2) for k, v in fams.items()}
            hours = [r.get("core_hours") for r in tuning]
            entry["core_hours"] = round(sum(hours), 1) if all(h is not None for h in hours) else None
        held = [r for r in mine if r["role"] == "heldback" and r.get("run")]
        if held:
            held_score, _ = _family_mean(held)
            entry["heldback_score"] = round(held_score, 2) if held_score is not None else None
            limit = th.get("heldback_flag_pts")
            if th.get("heldback_compare") == "family":
                # Each held-back family against the same family's tuning score.
                held_fams = _family_mean(held)[1]
                entry["heldback_family_scores"] = {k: round(v, 2) for k, v in held_fams.items()}
                tuned = entry["family_scores"]
                if limit is not None and entry["score"] is not None and held_fams:  # no flag on a missing score
                    flagged = sorted(f for f, v in held_fams.items()
                                     if tuned.get(f) is not None and v > tuned[f] + float(limit))
                    entry["heldback_flagged_families"] = flagged
                    entry["heldback_flag"] = bool(flagged)
            elif held_score is not None and entry["score"] is not None and limit is not None:
                entry["heldback_flag"] = held_score > entry["score"] + float(limit)
        entry["budget"] = _search_budget([r for r in mine if r["role"] == "budget"], th)
        refs = [r for r in mine if r["role"] == "reference"]
        if refs:
            entry["reference"] = _search_reference(refs)
        if gates:
            entry["status"] = "out (" + "; ".join(gates) + ")"
        elif entry["budget"]["verdict"] == "over":
            entry["status"] = "out (over budget: " + "; ".join(entry["budget"]["reasons"]) + ")"
        elif entry["score"] is None:
            entry["status"] = f"incomplete ({entry['runs_done']} run)"
        else:
            entry["status"] = "scored"
        combos_out.append(entry)

    scored = [c for c in combos_out if c["status"] == "scored"]
    leader = None
    contenders: list[str] = []
    if scored:
        best = min(c["score"] for c in scored)
        tied = [c for c in scored if c["score"] <= best + tie_pts]
        contenders = [c["name"] for c in tied]
        # Within tie_pts the cheaper wins; a candidate with unknown cost cannot win a tie on cost.
        leader = min(tied, key=lambda c: (c["core_hours"] is None, c["core_hours"] or 0.0, c["score"]))["name"]
    ranked = sorted(combos_out, key=lambda c: (c["score"] is None, c["score"] if c["score"] is not None else 0.0))
    return {
        "study": study["name"],
        "kind": "search",
        "preset": study["preset"],
        "question": study["question"],
        "decision": study["decision"],
        "thresholds": th,
        "seed": study["seed"],
        "combos": ranked,
        "runs": rows,
        "contenders": contenders,
        "leader": leader,
        "leader_budget_checked": bool(
            leader and next(c for c in combos_out if c["name"] == leader)["budget"]["verdict"] == "ok"
        ),
    }


def _search_reference(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Reported numbers of the reference cases: no limit applies and nothing here changes a status."""
    out = []
    for row in rows:
        coverage = row.get("layer_coverage")
        out.append({"benchmark": row["benchmark"], "cells": row.get("cells"), "hours": row.get("hours"),
                    "n_procs": row.get("n_procs"), "core_hours": row.get("core_hours"),
                    "status": row.get("status"),
                    "layer_coverage": round(coverage, 4) if coverage is not None else None})
    return out


def _search_budget(rows: list[dict[str, Any]], th: dict[str, Any]) -> dict[str, Any]:
    """Budget check on the budget cases (a car): half-car cells and wall hours at the budget cores."""
    run = [r for r in rows if r.get("run") or r.get("cells") is not None]
    if not run:
        return {"verdict": "not checked", "reasons": []}
    reasons: list[str] = []
    details = []
    for row in run:
        cells = row.get("cells")
        half = cells / 2.0 if isinstance(cells, (int, float)) and row.get("full_model") else cells
        wall = None
        if row.get("hours") is not None and row.get("n_procs") and th.get("budget_cores"):
            # Assumes linear parallel scaling from the cores it ran on to the budget's.
            wall = row["hours"] * row["n_procs"] / float(th["budget_cores"])
        fatal = [str(f) for f in row.get("mesh_fatal") or []]
        if any(f.startswith("mesh truncated") for f in fatal):
            reasons.append(f"{row['benchmark']}: cap reached")
        if half is not None and th.get("budget_cells_max") is not None and half > float(th["budget_cells_max"]):
            reasons.append(f"{row['benchmark']}: {half / 1e6:.1f} M half-car cells")
        if wall is not None and th.get("budget_wall_hours") is not None and wall > float(th["budget_wall_hours"]):
            reasons.append(f"{row['benchmark']}: {wall:.2f} h on {th['budget_cores']} cores")
        # Optional gates (from round 2): absent keys leave earlier studies' verdicts unchanged.
        if th.get("budget_gate_diverged") and row.get("status") == "diverged":
            reasons.append(f"{row['benchmark']}: diverged")
        coverage = row.get("layer_coverage")
        if th.get("budget_layer_coverage_min") is not None:
            minimum = float(th["budget_layer_coverage_min"])
            if coverage is None:
                reasons.append(f"{row['benchmark']}: layer coverage not found")
            elif coverage < minimum:
                reasons.append(f"{row['benchmark']}: prism layers on {coverage * 100:.1f} % of wall faces"
                               f" (minimum {minimum * 100:.0f} %)")
        details.append({"benchmark": row["benchmark"], "half_cells": half,
                        "wall_hours_at_budget_cores": round(wall, 2) if wall is not None else None,
                        "status": row.get("status"),
                        "layer_coverage": round(coverage, 4) if coverage is not None else None})
    return {"verdict": "over" if reasons else "ok", "reasons": reasons, "cases": details}


def _search_run_entry(study: dict[str, Any], case: dict[str, Any], combo: dict[str, Any],
                      cases_root: Path) -> dict[str, Any]:
    case_dir = cases_root / search_case_name(study["name"], combo["name"], case["benchmark"])
    entry: dict[str, Any] = {
        "combo": combo["name"],
        "benchmark": case["benchmark"],
        "family": case.get("family", case["benchmark"]),
        "role": case.get("role", "tuning"),
        "n_procs": case.get("n_procs"),
        "full_model": bool(case.get("full_model")),
        "run": False,
    }
    if case.get("score"):
        entry["score_on"] = case["score"]
    if not case_dir.is_dir():
        return entry
    entry["y_plus"] = read_built_y_plus(case_dir)  # known once generated, before any run
    try:
        res = evaluate_benchmark(case["benchmark"], case_dir)
    except Exception as exc:  # unfinished or broken case: report, do not guess
        entry["note"] = f"not evaluable: {exc}"
        return entry
    entry.update({
        "run": res.get("cd_sim") is not None or res.get("cl_sim") is not None or bool(res.get("mesh_fatal")),
        "cd": res.get("cd_sim"),
        "cl": res.get("cl_sim"),
        "cd_ref": res.get("cd_ref"),
        "cl_ref": res.get("cl_ref"),
        "status": res.get("status"),
        "usable": res.get("usable"),
        "mesh_fatal": res.get("mesh_fatal") or [],
        "cells": res.get("mesh_cells"),
        "hours": _read_clock_hours(case_dir),
        "stage_hours": read_stage_hours(case_dir),
        "layer_coverage": read_layer_extrusion(case_dir),
        "provenance": run_provenance(case_dir),
    })
    return entry


def evaluate_search(name: str, *, cases_root: Path | None = None) -> dict[str, Any]:
    study = load_study(name)
    root = cases_root or (REPO_ROOT / "cases")
    rows = [
        _search_run_entry(study, case, combo, root)
        for combo in search_combos(study)
        for case in study["cases"]
    ]
    report = score_search(study, rows)
    report["recorded_utc"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    report["provenance"] = evaluator_provenance(root)
    return report


def _plan_cell(value: Any) -> str:
    """Short text for one setting: a scheme string keeps only its scheme name."""
    if isinstance(value, str):
        words = [w for w in value.split() if w not in ("bounded", "Gauss")]
        return words[0] if words else value
    return json.dumps(value)


def print_search_plan(study: dict[str, Any]) -> None:
    combos = search_combos(study)
    keys = [p["key"] for p in study["space"]]
    short = [k.split(".")[-1] for k in keys]
    print(f"\n{study['name']} (search, preset {study['preset']}, seed {study['seed']})")
    print("  " + f"{'combo':<6}" + "".join(f"{s[:16]:>18}" for s in short))
    for c in combos:
        cells = [_plan_cell(c["settings"][k]) if k in c["settings"] else "preset" for k in keys]
        print("  " + f"{c['name']:<6}" + "".join(f"{v[:17]:>18}" for v in cells))
    for role in SEARCH_ROLES:
        n_cases = sum(1 for case in study["cases"] if case.get("role", "tuning") == role)
        if n_cases:
            print(f"  {role}: {n_cases} case(s) x {len(combos)} combinations = {n_cases * len(combos)} runs")


def print_search_report(report: dict[str, Any]) -> None:
    print(f"\n{report['study']} (search, preset {report['preset']})")
    print(f"  Question: {report['question']}")
    print(f"  {'combo':<6} {'score':>7} {'core-h':>8} {'cells':>11} {'held':>6}  {'y+ target: built':<26}"
          "budget / status")
    for c in report["combos"]:
        mark = "*" if c["name"] == report["leader"] else ("~" if c["name"] in report["contenders"] else " ")
        print(
            f" {mark}{c['name']:<6} {_fmt(c['score'], '.2f'):>7} {_fmt(c['core_hours'], '.1f'):>8} "
            f"{_fmt(c['max_cells']):>11} {_fmt(c.get('heldback_score'), '.2f'):>6}  "
            f"{_fmt_y_plus(c.get('y_plus_built')):<26}"
            f"{c['budget']['verdict']} / {c['status']}" + (" / HELD-BACK FLAG" if c.get("heldback_flag") else "")
        )
    if report["leader"]:
        checked = "" if report["leader_budget_checked"] else " (budget not yet checked)"
        print(f"  Leader: {report['leader']}{checked}; within {report['thresholds']['tie_pts']} pts: "
              + ", ".join(report["contenders"]))
    print("  y+ built is the generator's estimate from case_config.json (reported, not scored); "
          "clamped = first layer cut by maxFaceThicknessRatio.")
    print(f"  Decision rule: {report['decision']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="List the sensitivity studies")
    plan = sub.add_parser("plan", help="Show a search study's combinations and run count")
    plan.add_argument("name")
    gen = sub.add_parser("generate", help="Generate the variant cases of a study")
    gen.add_argument("name")
    gen.add_argument("--variant", default=None, help="Only this variant")
    gen.add_argument("--dry-run", "-n", action="store_true")
    gen.add_argument("--cases-root", type=Path, default=None)
    gen.add_argument("--combo", default=None, help="search studies: only this combination")
    gen.add_argument("--role", action="append", choices=SEARCH_ROLES, default=None,
                     help="search studies: case roles to generate (default: tuning; repeatable)")
    ev = sub.add_parser("evaluate", help="Compare finished variants with the baseline")
    ev.add_argument("name")
    ev.add_argument("--cases-root", type=Path, default=None)
    ev.add_argument("--record", action="store_true", help="Write sensitivity/<name>_results.json")
    ev.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if args.cmd == "list":
        entries = []
        for name, path in discover_studies().items():
            study = json.loads(path.read_text(encoding="utf-8"))
            entries.append((study.get("stage") or 9, name, study))
        for stage, name, study in sorted(entries, key=lambda x: (x[0], x[1])):
            st = f"S{stage}" if stage in (1, 2, 3) else "—"
            if study.get("kind") == "search":
                target = f"{len(study.get('cases', []))} benchmarks"
                count = f"{study.get('n_samples')} sampled combination(s)"
            else:
                target = str(study.get("benchmark"))
                count = f"{len(study.get('variants', []))} variant(s)"
            print(f"  {st:<3} {name:<32} {study.get('kind'):<9} {target:<26} {count}")
        return
    if args.cmd == "plan":
        print_search_plan(load_study(args.name))
        return
    is_search = load_study(args.name).get("kind") == "search"
    if args.cmd == "generate":
        if is_search:
            generate_search(args.name, combo=args.combo, roles=tuple(args.role or ["tuning"]),
                            dry_run=args.dry_run, cases_root=args.cases_root)
        else:
            generate_study(args.name, only=args.variant, dry_run=args.dry_run, cases_root=args.cases_root)
        return
    if is_search:
        report = evaluate_search(args.name, cases_root=args.cases_root)
    else:
        report = evaluate_study(args.name, cases_root=args.cases_root)
    if args.json:
        print(json.dumps(report, indent=2))
    elif is_search:
        print_search_report(report)
    else:
        print_report(report)
    if args.record:
        # An archived study records next to its spec, so its results stay with the record.
        out = discover_studies()[args.name].parent / "results" / f"{args.name}.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"\n  Recorded: {out.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
