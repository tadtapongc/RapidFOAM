#!/usr/bin/env python3
"""Draw the benchmark convergence plots and the validation summary chart.

Reads each benchmark's recorded ``results.json`` and ``reference.json`` plus the
force histories of its finished case (``<cases-root>/bench_<name>/postProcessing``
and ``case_config.json`` are enough), and writes:

- ``benchmarks/<name>/convergence.png`` — Cd / Cl history on the scored basis
  (body-only for the Ahmed cases, with the total drawn for comparison);
- ``benchmarks/validation_summary.png`` — scorecard: the signed error of every scored number
  against its fixed pass band, marked pass / fail / not usable and converged or not;
- ``benchmarks/validation_physics.png`` — Ahmed drag against slant angle and Tyrrell lift
  against ground height.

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
AHMED = (
    # benchmark, slant angle (deg), reference source label
    ("ahmed_0deg", 0.0, "Ahmed et al. 1984 (60 m/s)"),
    ("ahmed_12_5deg", 12.5, "Ahmed et al. 1984 (60 m/s)"),
    ("ahmed_25deg", 25.0, "Meile et al. 2011 (40 m/s)"),
    ("ahmed_35deg", 35.0, "Meile et al. 2011 (40 m/s)"),
)
TYRRELL = ("tyrrell026_freestream", "tyrrell026_ground_h0448", "tyrrell026_ground_h0224", "tyrrell026_ground_h0112")

# Scorecard rows: (group, benchmark, coefficient, row label). One row per scored number.
VALIDATION_GROUPS = ("Car bodies (wind tunnel)", "Wings (wind tunnel)")
SCORECARD = (
    ("Car bodies (wind tunnel)", "ahmed_0deg", "cd", "Ahmed body 0°, C_D"),
    ("Car bodies (wind tunnel)", "ahmed_12_5deg", "cd", "Ahmed body 12.5°, C_D"),
    ("Car bodies (wind tunnel)", "ahmed_25deg", "cd", "Ahmed body 25°, C_D"),
    ("Car bodies (wind tunnel)", "ahmed_35deg", "cd", "Ahmed body 35°, C_D"),
    ("Car bodies (wind tunnel)", "drivaer_notchback", "cd", "DrivAer full car, C_D"),
    ("Wings (wind tunnel)", "tyrrell026_freestream", "cl", "Tyrrell wing, free air, C_L"),
    ("Wings (wind tunnel)", "tyrrell026_freestream", "cd", "Tyrrell wing, free air, C_D"),
    ("Wings (wind tunnel)", "tyrrell026_ground_h0448", "cl", "Tyrrell wing, h/c 0.448, C_L"),
    ("Wings (wind tunnel)", "tyrrell026_ground_h0448", "cd", "Tyrrell wing, h/c 0.448, C_D"),
    ("Wings (wind tunnel)", "tyrrell026_ground_h0224", "cl", "Tyrrell wing, h/c 0.224, C_L"),
    ("Wings (wind tunnel)", "tyrrell026_ground_h0224", "cd", "Tyrrell wing, h/c 0.224, C_D"),
    ("Wings (wind tunnel)", "tyrrell026_ground_h0112", "cl", "Tyrrell wing, h/c 0.112, C_L"),
    ("Wings (wind tunnel)", "tyrrell026_ground_h0112", "cd", "Tyrrell wing, h/c 0.112, C_D"),
    ("Wings (wind tunnel)", "zerihan_double_datum_h0395", "cl", "Flap wing, datum, h/c 0.395, C_L"),
    ("Wings (wind tunnel)", "zerihan_double_datum_h0395", "cd", "Flap wing, datum, h/c 0.395, C_D"),
    ("Wings (wind tunnel)", "zerihan_double_datum_h0158", "cl", "Flap wing, datum, h/c 0.158, C_L"),
    ("Wings (wind tunnel)", "zerihan_double_datum_h0158", "cd", "Flap wing, datum, h/c 0.158, C_D"),
    ("Wings (wind tunnel)", "zerihan_double_low_h0395", "cl", "Flap wing, low flap, h/c 0.395, C_L"),
    ("Wings (wind tunnel)", "zerihan_double_low_h0395", "cd", "Flap wing, low flap, h/c 0.395, C_D"),
    ("Plausibility checks (no wind-tunnel data)", "naca0012_wing_a8", "cl", "NACA 0012 wing, C_L (theory estimate)"),
    ("Plausibility checks (no wind-tunnel data)", "naca0012_wing_a8", "cd", "NACA 0012 wing, C_D (theory estimate)"),
    ("Plausibility checks (no wind-tunnel data)", "naca4412_ground_h015", "cl",
     "NACA 4412 in ground effect, C_L (estimate)"),
)

# Convergence plots keep their own colours.
BLUE, GREEN, RED, GREY = "#1f77b4", "#2ca02c", "#d62728", "#7f7f7f"
# Summary figures: validated categorical slots 1-2 (dataviz reference palette, light surface),
# fixed status colours (always paired with a marker shape and a text label), text and chrome inks.
SIM, MEAS = "#257de0", "#f47230"
STATUS = {"PASS": "#0aac23", "FAIL": "#dc3c3d", "IN BAND, NOT USABLE": "#f18a59"}
STATUS_MARKER = {"PASS": "o", "FAIL": "X", "IN BAND, NOT USABLE": "D"}
INK, INK2, BAND, RULE = "#191919", "#666666", "#e6e6e6", "#bdbdbd"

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


def row_verdict(res: dict[str, Any], key: str) -> str:
    """Verdict of one scored number on the scorecard.

    A value inside its band is not a pass when the run itself is not usable (a mesh
    or solver failure), so that case gets its own verdict instead of "PASS".
    """
    if not res.get(f"{key}_ok"):
        return "FAIL"
    if not res.get("usable", True):
        return "IN BAND, NOT USABLE"
    return "PASS"


def _style(ax) -> None:
    ax.set_facecolor("white")
    ax.grid(True, axis="x", color="#eeeeee", lw=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(RULE)
    ax.tick_params(colors=INK2, labelcolor=INK)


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
    """Validation scorecard: signed error of every scored number against its fixed pass band."""
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    rows = []
    for group, name, key, label in SCORECARD:
        ref, res = _load(name)
        ref_val = ref["reference"][key]
        sim = res[f"{key}_sim"]
        rows.append({
            "group": group, "label": label.replace("C_D", "$C_D$").replace("C_L", "$C_L$"),
            "err": signed_error_pct(sim, ref_val), "tol": float(ref["reference"][f"{key}_tolerance_pct"]),
            "verdict": row_verdict(res, key), "converged": res.get("status") == "converged",
            "check": group not in VALIDATION_GROUPS,
        })

    # Layout top to bottom, with a header line before each group.
    y, ys, headers = 0.0, [], []
    for i, r in enumerate(rows):
        if i == 0 or r["group"] != rows[i - 1]["group"]:
            y += 0.6 if i else 0.0
            headers.append((y, r["group"]))
            y += 1.0
        ys.append(y)
        y += 1.0

    lo = min(-35.0, min(r["err"] - 5 for r in rows))
    hi = max(65.0, max(r["err"] + 5 for r in rows))
    fig, ax = plt.subplots(figsize=(12.5, 0.36 * y + 2.2))
    _style(ax)
    for r, yy in zip(rows, ys):
        ax.add_patch(plt.Rectangle((-r["tol"], yy - 0.32), 2 * r["tol"], 0.64, color=BAND, lw=0, zorder=1))
        color = INK2 if r["check"] else STATUS[r["verdict"]]
        filled = r["converged"]
        ax.plot([0, r["err"]], [yy, yy], color=color, lw=1.2, alpha=0.6, zorder=2)
        ax.scatter([r["err"]], [yy], s=70, marker=STATUS_MARKER[r["verdict"]], zorder=3,
                   facecolors=color if filled else "white", edgecolors=color, linewidths=1.8)
        side = ax.get_yaxis_transform()  # x in axes fraction, y in data
        ax.text(1.075, yy, f"{r['err']:+.1f} %", transform=side, va="center", ha="right", fontsize=9.5, color=INK)
        verdict = r["verdict"].lower() if r["check"] else r["verdict"]
        note = verdict + ("" if r["converged"] else ", not converged")
        ax.text(1.09, yy, note, transform=side, va="center", ha="left", fontsize=9.5, color=INK,
                fontweight="normal" if r["check"] else "bold")
    for yy, group in headers:
        ax.text(lo, yy, group, va="center", ha="left", fontsize=10.5, fontweight="bold", color=INK, zorder=4,
                bbox={"boxstyle": "square,pad=0.15", "fc": "white", "ec": "none"})
    ax.axvline(0, color=INK, lw=1.0, zorder=2)
    ax.set_xlim(lo, hi)
    ax.set_ylim(y - 0.4, -0.8)
    ax.set_yticks(ys)
    ax.set_yticklabels([r["label"] for r in rows], fontsize=9.5)
    ax.tick_params(axis="y", length=0)
    ax.set_xlabel("RapidFOAM minus reference, % of reference (negative = below the measurement)", color=INK)
    fig.suptitle("RapidFOAM v2606 validation scorecard: error of each scored number against its pass band",
                 x=0.01, ha="left", fontsize=12.5, fontweight="bold", color=INK)

    handles = [
        Patch(color=BAND, label="Pass band (fixed before the run)"),
        Line2D([], [], ls="", marker="o", ms=8, color=STATUS["PASS"], label="Pass"),
        Line2D([], [], ls="", marker="X", ms=8, color=STATUS["FAIL"], label="Fail"),
        Line2D([], [], ls="", marker="D", ms=7, color=STATUS["IN BAND, NOT USABLE"],
               label="In band, but run not usable (mesh checks)"),
        Line2D([], [], ls="", marker="o", ms=8, mfc="white", mec=INK2, mew=1.8,
               label="Hollow = stopped at its iteration limit (not converged)"),
        Line2D([], [], ls="", marker="o", ms=8, color=INK2, label="Grey = plausibility check, not validation"),
    ]
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.45, -0.075 * 20 / y), ncol=3,
              fontsize=9, frameon=False)
    fig.text(0.01, 0.005,
             "Not shown: experimental and grid (discretisation) uncertainty; the grid study is Stage 3. "
             "A two-coefficient case fails if either of its rows fails.",
             fontsize=8.5, color=INK2)
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    fig.savefig(out, dpi=130, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def plot_physics(out: Path) -> None:
    """Supporting figures: Ahmed drag against slant angle; Tyrrell lift against ground height."""
    import matplotlib.pyplot as plt

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5.4))

    # Ahmed: true angle axis, each reference source its own marker, no line across sources.
    sources: dict[str, str] = {}
    for name, angle, source in AHMED:
        ref, res = _load(name)
        rv, tol = ref["reference"]["cd"], ref["reference"]["cd_tolerance_pct"]
        first = source not in sources
        marker = sources.setdefault(source, "s" if not sources else "D")
        ax1.errorbar(angle, rv, yerr=rv * tol / 100.0, fmt=marker, color=MEAS, ms=8, capsize=4, lw=1.2,
                     label=f"Measured, {source}, with pass band" if first else None)
        conv = res.get("status") == "converged"
        ax1.plot(angle + 0.9, res["cd_sim"], "o", ms=8, mec=SIM, mew=1.8, mfc=SIM if conv else "white")
        ax1.annotate(f"{signed_error_pct(res['cd_sim'], rv):+.1f} %", (angle + 0.9, res["cd_sim"]),
                     textcoords="offset points", xytext=(8, 0), va="center", fontsize=9, color=INK)
    ax1.plot([], [], "o", ms=8, color=SIM, label="RapidFOAM, body-only $C_D$ (filled = converged)")
    ax1.set_xticks([a for _, a, _ in AHMED])
    ax1.set_xticklabels([f"{a:g}°" for _, a, _ in AHMED])
    ax1.set_xlim(-4, 40)
    ax1.set_xlabel("Rear slant angle", color=INK)
    ax1.set_ylabel("Drag coefficient $C_D$", color=INK)
    ax1.set_title("Ahmed body: drag against rear slant angle", loc="left", fontweight="bold", color=INK)
    ax1.legend(loc="upper left", fontsize=8.5, frameon=False)

    # Tyrrell: lift against h/c on a log axis (each step halves the height).
    hc, meas, sim, tol = [], [], [], []
    for name in TYRRELL:
        ref, res = _load(name)
        hc.append(float(ref["conditions"]["h_over_c"]))
        meas.append(ref["reference"]["cl"])
        tol.append(ref["reference"]["cl_tolerance_pct"])
        sim.append(res["cl_sim"])
    ax2.fill_between(hc, [m * (1 - t / 100) for m, t in zip(meas, tol)],
                     [m * (1 + t / 100) for m, t in zip(meas, tol)], color=BAND, lw=0,
                     label=f"Pass band (±{tol[0]:g} %)")
    ax2.plot(hc, meas, "s-", color=MEAS, ms=8, lw=2, label="Measured, transition fixed (Zerihan 2001)")
    ax2.plot(hc, sim, "o-", color=SIM, ms=8, lw=2, label="RapidFOAM, y⁺ ≈ 1 mesh")
    for h, s, m in zip(hc, sim, meas):
        ax2.annotate(f"{signed_error_pct(s, m):+.1f} %", (h, s), textcoords="offset points", xytext=(-9, -9),
                     ha="right", va="top", fontsize=9, color=INK, zorder=5,
                     bbox={"boxstyle": "square,pad=0.1", "fc": "white", "ec": "none"})
    ax2.set_xscale("log")
    ax2.set_xticks(hc)
    ax2.set_xticklabels([f"{h:g}" + ("\n(free air)" if h > 1 else "") for h in hc])
    ax2.minorticks_off()
    ax2.set_xlim(5.0, 0.09)
    ax2.set_ylim(0.45, None)  # inverted: free air on the left, closest to the ground on the right
    ax2.set_xlabel("Ground height h/c (log scale, closer to the ground to the right)", color=INK)
    ax2.set_ylabel("Downforce coefficient $C_L$", color=INK)
    ax2.set_title("Tyrrell 026 wing: downforce from free air into ground effect", loc="left",
                  fontweight="bold", color=INK)
    ax2.legend(loc="upper left", fontsize=8.5, frameon=False)

    for ax in (ax1, ax2):
        _style(ax)
        ax.grid(True, axis="y", color="#eeeeee", lw=0.8)
        ax.spines["left"].set_visible(True)
        ax.spines["left"].set_color(RULE)
    fig.tight_layout()
    fig.savefig(out, dpi=130, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw benchmark convergence plots and the summary chart.")
    parser.add_argument("--cases-root", type=Path, default=REPO_ROOT / "cases",
                        help="Folder holding the finished cases named in each results.json (default: ./cases)")
    parser.add_argument("names", nargs="*", help="Benchmarks to plot (default: all with results.json)")
    parser.add_argument("--no-summary", action="store_true", help="Skip the summary figures")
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
        for fname, draw in (("validation_summary.png", plot_summary), ("validation_physics.png", plot_physics)):
            out = BENCHMARKS_DIR / fname
            draw(out)
            print(f"  Saved: {out.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
