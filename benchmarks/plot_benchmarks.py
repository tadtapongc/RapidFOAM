#!/usr/bin/env python3
"""Draw the benchmark convergence plots and the validation summary chart.

Reads each benchmark's recorded ``results.json`` and ``reference.json`` plus the
force histories of its finished case (``<cases-root>/bench_<name>/postProcessing``
and ``case_config.json`` are enough), and writes:

- ``benchmarks/<name>/convergence.png`` — Cd / Cl history on the scored basis
  (body-only for the Ahmed cases, with the total drawn for comparison);
- ``benchmarks/validation_summary.png`` — Ahmed slant-angle polar, Tyrrell lift into ground
  effect, the two-element wing and full car, and the remaining wing checks.

The coefficients use the same force reading, symmetry scaling and averaging
window as ``run_benchmark.py evaluate``, so the plotted means match the recorded
``cd_sim`` / ``cl_sim``.

Needs matplotlib (``pip install rapidfoam[plot]``). Example:
    python benchmarks/plot_benchmarks.py --cases-root cases
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BENCHMARKS_DIR = Path(__file__).resolve().parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from rapidfoam.core import caseconfig  # noqa: E402
from rapidfoam.postproc.forces import (  # noqa: E402
    axis_config_from_dict,
    find_force_files,
    find_per_part_force_files,
    is_symmetry_case,
    read_forces,
)

WINDOW = 200
AHMED = ("ahmed_0deg", "ahmed_12_5deg", "ahmed_25deg", "ahmed_35deg")
# Slant angles and reference sources are read from each case's reference.json (see ahmed_series).
REF_MARKERS = ("o", "D", "^", "v")
AHMED_LABELS = ("0°", "12.5°\n(min drag)", "25°\n(peak)", "35°\n(detached)")
TYRRELL = (
    ("tyrrell026_freestream", "free air\n(h/c 3.36)"),
    ("tyrrell026_ground_h0448", "h/c 0.448"),
    ("tyrrell026_ground_h0224", "h/c 0.224"),
    ("tyrrell026_ground_h0112", "h/c 0.112"),
)
WING_DRAG = (
    ("tyrrell026_freestream", "cd", "Tyrrell\nfree air"),
    ("tyrrell026_ground_h0448", "cd", "Tyrrell\nh/c 0.448"),
    ("tyrrell026_ground_h0224", "cd", "Tyrrell\nh/c 0.224"),
    ("tyrrell026_ground_h0112", "cd", "Tyrrell\nh/c 0.112"),
    ("zerihan_double_datum_h0395", "cd", "Flap wing\ndatum, h/c 0.395"),
    ("zerihan_double_datum_h0158", "cd", "Flap wing\ndatum, h/c 0.158"),
    ("zerihan_double_low_h0395", "cd", "Flap wing\nlow flap, h/c 0.395"),
)
CAR = (("drivaer_notchback", "cd", "Drag $C_D$\n(scored)"),)
CHECKS = (
    ("naca0012_wing_a8", "cl", "NACA 0012 $C_L$\n(theory est.)"),
    ("naca0012_wing_a8", "cd", "NACA 0012 $C_D$\n(theory est.)"),
    ("naca4412_ground_h015", "cl", "NACA 4412 $C_L$\n(estimate)"),
)
# Two-element wing lift against height: the measured curve comes from the first case's
# reference_curve; every listed case adds one simulated point.
FLAP_CURVES = (
    ("Datum flap", ("zerihan_double_datum_h0395", "zerihan_double_datum_h0158"), "o", "#d62728"),
    ("Low flap (-8.5°)", ("zerihan_double_low_h0395",), "D", "#ff7f0e"),
)

BLUE, GREEN, RED, GREY = "#1f77b4", "#2ca02c", "#d62728", "#7f7f7f"


def _load(name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    bdir = BENCHMARKS_DIR / name
    ref = json.loads((bdir / "reference.json").read_text(encoding="utf-8"))
    res = json.loads((bdir / "results.json").read_text(encoding="utf-8"))
    return ref, res


def case_dir_for(name: str, res: dict[str, Any], cases_root: Path) -> Path:
    """The case a recorded result came from, under ``cases_root``.

    ``results.json`` records the evaluated case (e.g. ``cases/bench_ahmed_0deg_60ms``), which need
    not be ``bench_<name>``; its folder name is looked up in ``cases_root``. Older results without
    the field fall back to ``bench_<name>``.
    """
    recorded = res.get("case_dir")
    folder = Path(str(recorded).replace("\\", "/")).name if recorded else f"bench_{name}"
    return cases_root / folder


def signed_error_pct(sim: float, ref: float) -> float:
    """Signed error in per cent (``results.json`` stores the magnitude only)."""
    return (sim / ref - 1.0) * 100.0


def _q_area(ref: dict[str, Any]) -> float:
    cond = ref["conditions"]
    return 0.5 * float(cond["rho_kg_m3"]) * float(cond["velocity_m_s"]) ** 2 * float(cond["aref_full_m2"])


def coefficient_history(case_dir: Path, ref: dict[str, Any]) -> dict[str, Any]:
    """Full-model Cd/Cl histories: total and on the scored basis (``force_parts``)."""
    cfg = caseconfig.read_case_config(case_dir=case_dir)
    drag_idx, drag_sign, df_idx, df_sign, _da, _fa = axis_config_from_dict(cfg)
    scale = (2.0 if is_symmetry_case(case_dir=case_dir) else 1.0) / _q_area(ref)

    times, drags, dfs = read_forces(find_force_files(case_dir), drag_idx, drag_sign, df_idx, df_sign)
    total_cd = [d * scale for d in drags]
    total_cl = [f * scale for f in dfs]
    parts = ref["reference"].get("force_parts") or []
    if not parts:
        return {"times": times, "cd": total_cd, "cl": total_cl, "total_cd": None}

    part_files = find_per_part_force_files(case_dir)
    missing = [p for p in parts if p not in part_files]
    if missing:
        raise SystemExit(f"{case_dir}: no per-part force files for {', '.join(missing)}")
    cd = [0.0] * len(times)
    cl = [0.0] * len(times)
    for part in parts:
        ptimes, pdrags, pdfs = read_forces(part_files[part], drag_idx, drag_sign, df_idx, df_sign)
        if len(ptimes) != len(times):
            raise SystemExit(f"{case_dir}: {part} has {len(ptimes)} samples, total has {len(times)}")
        cd = [a + d * scale for a, d in zip(cd, pdrags)]
        cl = [a + f * scale for a, f in zip(cl, pdfs)]
    return {"times": times, "cd": cd, "cl": cl, "total_cd": total_cd}


def _status_tag(res: dict[str, Any]) -> str:
    converged = res.get("status") == "converged"
    if not res.get("passed"):
        return "FAIL" if converged else "FAIL, NOT CONVERGED"
    return "PASS" if converged else "WITHIN TOLERANCE, NOT CONVERGED"


def bar_tag(res: dict[str, Any], key: str) -> str:
    """Verdict printed on a summary bar.

    A value inside its band is not a pass when the run itself is not usable (a mesh
    or solver failure), so that case is labelled separately instead of "PASS".
    """
    if not res.get(f"{key}_ok"):
        return "FAIL"
    if not res.get("usable", True):
        return "IN BAND,\nRUN NOT USABLE"
    return "PASS"


def is_plausibility_check(ref: dict[str, Any]) -> bool:
    """True when a benchmark's scored source is an estimate, not a wind-tunnel measurement.

    Read from the scored (first) source in ``reference.json``: its citation starts with
    "Theory estimate" or "No published measurement". Such cases are drawn grey and
    labelled as checks, never as validation.
    """
    citation = str((ref.get("sources") or [{}])[0].get("citation", ""))
    return citation.startswith(("Theory estimate", "No published measurement"))


def _source_label(source: dict[str, Any], velocity: float) -> str:
    """'Ahmed et al. 1984 (60 m/s)' from a reference source entry."""
    import re

    citation = str(source.get("citation", ""))
    surname = citation.split(",")[0].strip()
    year = re.search(r"\((\d{4})\)", citation)
    return f"{surname} et al. {year.group(1) if year else '?'} ({velocity:g} m/s)"


def ahmed_series() -> dict[str, Any]:
    """Ahmed cases grouped by their scored reference source.

    Returns ``angles`` (slant angle per case, from the generator settings) and
    ``groups``: one entry per scored source, with its label and the case indices.
    Cases scored against different sources were measured at different speeds, so
    neither the reference nor the simulated values are joined across groups.
    """
    angles, groups = [], {}
    for i, name in enumerate(AHMED):
        ref, _ = _load(name)
        angles.append(float(ref["generator"]["slant_deg"]))
        label = _source_label(ref["sources"][0], float(ref["conditions"]["velocity_m_s"]))
        groups.setdefault(label, []).append(i)
    return {"angles": angles, "groups": list(groups.items())}


def _yplus_span(names) -> tuple[float, float] | None:
    """Range of the recorded mean y+ on the lifting surfaces (ground and endplates left out)."""
    values = []
    for name in names:
        _, res = _load(name)
        for patch, data in ((res.get("yplus") or {}).get("patches") or {}).items():
            if patch != "ground" and "endplate" not in patch and (data or {}).get("average") is not None:
                values.append(float(data["average"]))
    return (min(values), max(values)) if values else None


def _verdict_color(tag: str) -> str:
    return "#1a7a1a" if tag == "PASS" else RED


def _pct_bars(ax, items, title: str, label_box: dict[str, Any]) -> None:
    """Simulated value as % of its reference, with each item's acceptance band.

    Bars start at 0 % so their heights compare fairly. Plausibility checks (no
    wind-tunnel data) are drawn grey with a lower-case verdict.
    """
    top = 135.0
    tols: list[float] = []
    labelled: set[str] = set()
    for i, (name, key, _label) in enumerate(items):
        ref, res = _load(name)
        rv = ref["reference"][key]
        tol = ref["reference"][f"{key}_tolerance_pct"]
        sim = res[f"{key}_sim"]
        pct = sim / rv * 100.0
        check = is_plausibility_check(ref)
        ax.bar(i, 2 * tol, bottom=100 - tol, width=0.6, color=GREEN, alpha=0.15, ls="--", ec=GREEN,
               label="Acceptance band" if i == 0 else None)
        kind = "check" if check else "validation"
        ax.bar(i, pct, width=0.4, color=GREY if check else BLUE, alpha=0.9,
               label=None if kind in labelled else
               ("Plausibility check, no wind-tunnel data (% of estimate)" if check
                else "RapidFOAM simulated (% of measured)"))
        labelled.add(kind)
        tag = bar_tag(res, key)
        color = "#1a4d7a" if tag == "PASS" else RED
        if check:
            tag, color = tag.lower(), "#555555"
        # Value above the bar, tolerance under the band: neither depends on the bar's width.
        ax.text(i, pct + 1.5, f"{sim:.3g}\n{pct - 100:+.1f}%\n{tag}", ha="center", va="bottom",
                color=color, fontweight="bold", fontsize=8.5, bbox=label_box)
        tols.append(tol)
        top = max(top, pct + 45.0, 100 + tol + 45.0)  # headroom for the label and the legend
    ax.axhline(100, color=RED, ls="--", lw=1.5, label="Reference target (100%)")
    ax.set_xticks(range(len(items)))
    ax.set_xticklabels([f"{w[2]}\n±{t:g}%" for w, t in zip(items, tols)], fontsize=8.5)
    ax.set_ylim(0, top)
    ax.set_ylabel("Simulated / Reference (%)")
    ax.set_title(title, fontweight="bold")
    ax.legend(loc="upper right", fontsize=8.5)


def _yplus(res: dict[str, Any], ref: dict[str, Any]) -> float | None:
    patches = ((res.get("yplus") or {}).get("patches") or {})
    for name in list(ref["reference"].get("force_parts") or []) + [p for p in patches if p != "ground"]:
        avg = (patches.get(name) or {}).get("average")
        if avg is not None:
            return float(avg)
    return None


def plot_convergence(name: str, case_dir: Path, out: Path) -> None:
    import matplotlib.pyplot as plt

    ref, res = _load(name)
    hist = coefficient_history(case_dir, ref)
    times = hist["times"]
    if not times:
        raise SystemExit(f"{case_dir}: no force history")
    rv = ref["reference"]
    basis = "body only" if rv.get("force_parts") else "total"
    w0 = times[max(0, len(times) - WINDOW)]
    n_iter = int(times[-1])
    state = "converged" if res.get("status") == "converged" else "endTime, not converged"
    cells = res.get("mesh_cells")
    yp = _yplus(res, ref)
    sub = " | ".join(
        s for s in (
            "OpenFOAM v2606",
            f"{cells / 1e6:.2f}M cells" if cells else None,
            f"y+={yp:.1f}" if yp is not None else None,
            f"{n_iter} iters ({state})",
            f"mesh {res.get('mesh_verdict')}",
        ) if s
    )

    fig, axes = plt.subplots(2, 1, figsize=(10, 6.6), sharex=True)
    fig.suptitle(f"{ref['title']}  [{_status_tag(res)}]\n{sub}", fontsize=12, fontweight="bold")

    panels = (
        (axes[0], "cd", BLUE, f"Simulated $C_d$ ({basis})", "Drag Coefficient ($C_d$)"),
        (axes[1], "cl", GREEN, "Simulated $C_l$ (downforce +)", "Downforce Coeff ($C_l$)"),
    )
    for ax, key, color, label, ylabel in panels:
        series = hist[key]
        mean = statistics.mean(series[-WINDOW:])
        ax.plot(times, series, color=color, lw=1.5, label=label)
        if key == "cd" and hist["total_cd"] is not None:
            ax.plot(times, hist["total_cd"], color=GREY, lw=1.0, alpha=0.7, label="Total $C_d$ (with stilts)")
        ax.axvspan(w0, times[-1], color=color, alpha=0.10, label=f"Avg window ({WINDOW} iters)")
        ax.axhline(mean, color=color, ls=":", lw=1.3, label=f"Mean {'$C_d$' if key == 'cd' else '$C_l$'} = {mean:.4f}")
        ref_val, tol = rv.get(key), rv.get(f"{key}_tolerance_pct")
        if ref_val is not None:
            ax.axhline(ref_val, color=RED, ls="--", lw=1.5,
                       label=f"Ref {'$C_d$' if key == 'cd' else '$C_l$'} = {ref_val:.3f}"
                       + (f" (±{tol:g}%)" if tol else ""))
            if tol:
                band = abs(ref_val) * tol / 100.0
                ax.axhspan(ref_val - band, ref_val + band, color=RED, alpha=0.08)
        # Zoom past the start-up transient: the last 60 % of the run plus the reference band.
        tail = series[int(len(series) * 0.4):]
        lo, hi = min(tail), max(tail)
        if ref_val is not None:
            band = abs(ref_val) * (tol or 0) / 100.0
            lo, hi = min(lo, ref_val - band), max(hi, ref_val + band)
        if hist["total_cd"] is not None and key == "cd":
            total_tail = hist["total_cd"][int(len(series) * 0.4):]
            lo, hi = min(lo, min(total_tail)), max(hi, max(total_tail))
        pad = 0.15 * (hi - lo or abs(hi) or 1.0)
        ax.set_ylim(lo - pad, hi + pad)
        ax.set_ylabel(ylabel)
        ax.grid(True, ls="--", alpha=0.4)
        ax.set_facecolor("#f9f9f9")
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=5, fontsize=8.5, frameon=False)
    axes[1].set_xlabel("SIMPLEC Iteration")
    fig.tight_layout()
    fig.savefig(out, dpi=130, bbox_inches="tight")
    plt.close(fig)


def plot_summary(out: Path) -> None:
    import matplotlib.pyplot as plt

    fig = plt.figure(figsize=(25, 12.5))
    grid = fig.add_gridspec(2, 12)
    ax1, axt, axf = (fig.add_subplot(grid[0, k:k + 4]) for k in (0, 4, 8))
    axd = fig.add_subplot(grid[1, 0:6])
    axc = fig.add_subplot(grid[1, 6:8])
    axn = fig.add_subplot(grid[1, 8:12])
    fig.suptitle("RapidFOAM OpenFOAM v2606 Validation Summary (SIMPLEC, k-ω SST, Two-Pass Meshing)",
                 fontsize=13, fontweight="bold")

    # Ahmed polar: reference, scored body-only Cd, total with stilts.
    refs, body, total, results = [], [], [], []
    for name in AHMED:
        ref, res = _load(name)
        refs.append(ref["reference"]["cd"])
        body.append(res["cd_sim"])
        total.append(res.get("cd_total"))
        results.append(res)
    series = ahmed_series()
    x = series["angles"]
    label_box = {"boxstyle": "round,pad=0.2", "fc": "white", "ec": "none", "alpha": 0.85}
    # One line per scored source; RapidFOAM lines break where the source (and speed) changes.
    for k, (label, idx) in enumerate(series["groups"]):
        marker = REF_MARKERS[k % len(REF_MARKERS)]
        ax1.plot([x[i] for i in idx], [refs[i] for i in idx], marker + "--", color=RED, lw=2,
                 label=f"Wind tunnel: {label}")
        ax1.plot([x[i] for i in idx], [body[i] for i in idx], "s-", color=GREEN, lw=2.2,
                 label="RapidFOAM body-only $C_d$ (scored)" if k == 0 else None)
        ax1.plot([x[i] for i in idx], [total[i] for i in idx], "^-", color=BLUE, lw=1.4, alpha=0.8,
                 label="RapidFOAM total $C_d$ (body + 4 stilts)" if k == 0 else None)
    # Other published values at the same angles (not scored), e.g. Ahmed 1984 at 25 and 35 deg.
    extra_labelled = set()
    for i, name in enumerate(AHMED):
        ref, _ = _load(name)
        for src in ref["sources"][1:]:
            if src.get("cd") is None:
                continue
            # Same study as a scored group (e.g. Ahmed 1984 at 60 m/s): reuse that label's speed.
            base = _source_label(src, 0.0).rsplit(" (", 1)[0]
            label = next((g for g, _ in series["groups"] if g.startswith(base)), base) + ", not scored"
            ax1.plot([x[i]], [src["cd"]], "o", mfc="white", mec=RED, mew=1.6, ms=7,
                     label=None if label in extra_labelled else f"Wind tunnel: {label}")
            extra_labelled.add(label)
    for i, res in enumerate(results):
        tag = bar_tag(res, "cd").replace("\n", " ")
        conv = "" if res["status"] == "converged" else "\nnot conv."
        ax1.annotate(f"{body[i]:.3f}\n{signed_error_pct(body[i], refs[i]):+.1f}% {tag}{conv}", (x[i], body[i]),
                     textcoords="offset points", xytext=(9, 5), ha="left", va="bottom", fontsize=8.5,
                     color=_verdict_color(tag), bbox=label_box, zorder=5)
        ax1.annotate(f"{refs[i]:.3f}", (x[i], refs[i]), textcoords="offset points", xytext=(9, -6),
                     ha="left", va="top", fontsize=8.5, color=RED, bbox=label_box, zorder=5)
    ax1.set_xticks(x)
    ax1.set_xlim(-2.5, 41.0)
    ax1.set_xticklabels(AHMED_LABELS)
    ax1.set_xlabel("Rear Slant Angle (to scale)")
    ax1.set_ylabel("Drag Coefficient ($C_d$)")
    ax1.set_ylim(0.20, 0.38)
    ax1.set_title("Ahmed Bluff-Body Slant-Angle Polar", fontweight="bold")
    ax1.legend(loc="upper left", fontsize=8.5)

    # Tyrrell 026 lift from free air into ground effect: measured, its acceptance band, simulated.
    t_ref, t_sim, t_res, t_tol = [], [], [], []
    for name, _label in TYRRELL:
        ref, res = _load(name)
        t_ref.append(ref["reference"]["cl"])
        t_tol.append(ref["reference"]["cl_tolerance_pct"])
        t_sim.append(res["cl_sim"])
        t_res.append(res)
    # Ground heights 0.448 / 0.224 / 0.112 halve at each step, so equal spacing is a true log scale;
    # free air (h/c 3.36) is off that scale, so it is drawn apart, behind a break, and not joined.
    xt = [0.0, 1.4, 2.4, 3.4]
    ground = [1, 2, 3]
    for idx, band_label in (([0], None), (ground, f"Acceptance band (±{t_tol[0]:g}%)")):
        xs = [xt[i] for i in idx] if len(idx) > 1 else [xt[idx[0]] - 0.15, xt[idx[0]] + 0.15]
        lo_b = [t_ref[i] * (1 - t_tol[i] / 100) for i in idx] * (1 if len(idx) > 1 else 2)
        hi_b = [t_ref[i] * (1 + t_tol[i] / 100) for i in idx] * (1 if len(idx) > 1 else 2)
        axt.fill_between(xs, lo_b, hi_b, color=RED, alpha=0.10, label=band_label)
    axt.plot([xt[0]], [t_ref[0]], "o", color=RED)
    axt.plot([xt[i] for i in ground], [t_ref[i] for i in ground], "o--", color=RED, lw=2,
             label="Measured, transition fixed (Zerihan 2001)")
    span = _yplus_span([n for n, _ in TYRRELL])
    yp = f", mean y+ {span[0]:.1f}-{span[1]:.1f}" if span else ""
    axt.plot([xt[0]], [t_sim[0]], "s", color=GREEN, ms=7)
    axt.plot([xt[i] for i in ground], [t_sim[i] for i in ground], "s-", color=GREEN, lw=2.2,
             label=f"RapidFOAM, 15 µm first layer{yp}")
    axt.axvline(0.7, color=GREY, ls=":", lw=1.2)
    axt.text(0.7, 0.02, "axis break", transform=axt.get_xaxis_transform(), rotation=90, ha="right",
             va="bottom", fontsize=8, color=GREY)
    for i, res in enumerate(t_res):
        tag = bar_tag(res, "cl").replace("\n", " ")
        axt.annotate(f"{t_sim[i]:.3f}\n{signed_error_pct(t_sim[i], t_ref[i]):+.1f}% {tag}",
                     (xt[i], t_sim[i]), textcoords="offset points", xytext=(8, -8), ha="left", va="top",
                     fontsize=8.5, color=_verdict_color(tag), bbox=label_box, zorder=5)
    axt.set_xticks(xt)
    axt.set_xticklabels([label for _, label in TYRRELL])
    axt.set_xlim(-0.4, 3.9)
    low = min(min(t_sim), min(r * (1 - t / 100) for r, t in zip(t_ref, t_tol)))
    high = max(max(t_sim), max(r * (1 + t / 100) for r, t in zip(t_ref, t_tol)))
    axt.set_ylim(low - 0.15 * (high - low), high + 0.25 * (high - low))  # room for labels and legend
    axt.set_xlabel("Ground height (ground points to scale: each step halves h/c)")
    axt.set_ylabel("Downforce Coefficient ($C_L$)")
    axt.set_title("Tyrrell 026 Wing: Free Air into Ground Effect", fontweight="bold")
    axt.legend(loc="upper left", fontsize=8.5)

    # Two-element wing lift against height: measured curves and bands, simulated points.
    for setting, names, marker, color in FLAP_CURVES:
        ref0, _ = _load(names[0])
        pts = sorted(ref0["reference_curve"]["points"], key=lambda q: q["h_over_c"])
        tol = ref0["reference"]["cl_tolerance_pct"]
        hc = [q["h_over_c"] for q in pts]
        cl = [q["cl"] for q in pts]
        # Zerihan's datum curve is discontinuous at flow_regions.boundary_h_over_c: never join across it.
        boundary = ((ref0["reference_curve"].get("flow_regions") or {}).get("boundary_h_over_c"))
        if boundary is None:
            segments = [list(range(len(hc)))]
        else:
            segments = [[k for k, h in enumerate(hc) if h < boundary], [k for k, h in enumerate(hc) if h >= boundary]]
        for n_seg, seg in enumerate(s for s in segments if s):
            sh, sc = [hc[k] for k in seg], [cl[k] for k in seg]
            axf.fill_between(sh, [c * (1 - tol / 100) for c in sc], [c * (1 + tol / 100) for c in sc],
                             color=color, alpha=0.08)
            axf.plot(sh, sc, marker + "--", color=color, lw=1.8, ms=4.5,
                     label=None if n_seg else
                     f"Measured, {setting.lower()} (Zerihan 2001, free transition) ±{tol:g}%"
                     + (f"; break at h/c {boundary:g}" if boundary is not None else ""))
        sims = []
        for name in names:
            ref, res = _load(name)
            h = float(ref["conditions"]["h_over_c"])
            sims.append((h, res["cl_sim"]))
            tag = bar_tag(res, "cl").replace("\n", " ")
            axf.annotate(f"{res['cl_sim']:.3f}\n{signed_error_pct(res['cl_sim'], ref['reference']['cl']):+.1f}% {tag}",
                         (h, res["cl_sim"]), textcoords="offset points", xytext=(8, -8), ha="left", va="top",
                         fontsize=8.5, color=_verdict_color(tag), bbox=label_box, zorder=5)
        sims.sort()
        span = _yplus_span(names)
        yp = f", mean y+ {span[0]:.1f}-{span[1]:.1f}" if span else ""
        axf.plot([h for h, _ in sims], [c for _, c in sims], "s", color=GREEN, ms=8, mec=color, mew=1.5,
                 label=f"RapidFOAM, {setting.lower()}: {len(sims)} run{'s' if len(sims) > 1 else ''} "
                       f"(15 µm first layer{yp})")
    axf.set_xlim(0.63, 0.08)  # inverted (closer to the ground to the right), linear in h/c
    axf.set_xlabel("Ground height h/c (closer to the ground to the right)")
    axf.set_ylabel("Downforce Coefficient ($C_L$)")
    axf.set_title("Two-Element Wing: Downforce against Ground Height", fontweight="bold")
    axf.legend(loc="upper left", fontsize=8)

    _pct_bars(axd, WING_DRAG, "Wing Drag (Tyrrell: transition fixed; flap wing: free transition)", label_box)
    _pct_bars(axc, CAR, "DrivAer Full Car (standard)", label_box)
    # DrivAer lift is reported, not scored: drawn hatched beside the drag bar, with no band.
    ref, res = _load("drivaer_notchback")
    lift_meas = float(ref["sources"][0]["cl_lift_up"])
    lift_sim = -float(res["cl_sim"])  # cl_sim is downforce; the reference lift is positive upward
    pct = lift_sim / lift_meas * 100.0
    axc.bar(1, pct, width=0.4, color="white", ec=GREY, hatch="//", lw=1.2, label="Lift, reported only (no band)")
    axc.text(1, pct + 1.5, f"lift {lift_sim:.3f}\n{pct - 100:+.1f}%\nnot scored", ha="center", va="bottom",
             color="#555555", fontweight="bold", fontsize=8.5, bbox=label_box)
    axc.set_xticks([0, 1])
    axc.set_xticklabels([CAR[0][2] + f"\n±{ref['reference']['cd_tolerance_pct']:g}%", "Lift $C_L$\n(reported)"],
                        fontsize=8.5)
    axc.set_xlim(-0.6, 1.6)
    axc.legend(loc="upper right", fontsize=7.5)
    _pct_bars(axn, CHECKS, "NACA Plausibility Checks (no wind-tunnel data)", label_box)

    for ax in (ax1, axt, axf, axd, axc, axn):
        ax.grid(True, ls="--", alpha=0.4)
        ax.set_facecolor("#f9f9f9")
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    fig.tight_layout()
    fig.savefig(out, dpi=130, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw benchmark convergence plots and the summary chart.")
    parser.add_argument("--cases-root", type=Path, default=REPO_ROOT / "cases",
                        help="Folder holding the finished cases named in each results.json (default: ./cases)")
    parser.add_argument("names", nargs="*", help="Benchmarks to plot (default: all with results.json)")
    parser.add_argument("--no-summary", action="store_true", help="Skip validation_summary.png")
    args = parser.parse_args()

    try:
        import matplotlib
    except ImportError:
        sys.exit("ERROR: pip install matplotlib (or: pip install rapidfoam[plot])")
    matplotlib.use("Agg")

    names = args.names or sorted(
        p.name for p in BENCHMARKS_DIR.iterdir() if (p / "results.json").is_file() and (p / "reference.json").is_file()
    )
    for name in names:
        out = BENCHMARKS_DIR / name / "convergence.png"
        plot_convergence(name, case_dir_for(name, _load(name)[1], args.cases_root), out)
        print(f"  Saved: {out.relative_to(REPO_ROOT)}")
    if not args.no_summary:
        out = BENCHMARKS_DIR / "validation_summary.png"
        plot_summary(out)
        print(f"  Saved: {out.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
