#!/usr/bin/env python3
"""Auto-stop monitor: stops simpleFoam on convergence or divergence.

This file is the canonical kernel, copied verbatim into generated cases (with a
small generated constants header) and imported by
``rapidfoam.postproc.convergence_monitor`` for the local ``rapidfoam-monitor``
CLI — keeping it the only copy of the force-parsing/convergence/guard logic so
the local and cluster monitors cannot drift. It is deliberately
dependency-free and annotation-free so it runs on the cluster's Python (3.6+).

Checks force.dat every INTERVAL seconds. When both drag and downforce variation
drop below THRESHOLD over the last WINDOW iterations, modifies controlDict to set
stopAt=writeNow for a clean exit. With RULE "blocks" the test is instead the
iterative uncertainty: half the range of the last N_BLOCKS averages of
BLOCK_ITERS iterations each, as a percentage of the force, must be below
THRESHOLD; a lift that keeps oscillating around a settled average then passes.
Independently, it watches for divergence: when
a force outruns the median of its trailing BLOWUP_WINDOW samples by
BLOWUP_FACTOR, the solver is stopped gracefully (writeNow) so the run does not
waste walltime and lose every result to a floating-point exception.
"""

import json
import math
import os
import re
import statistics
import sys
import time
from pathlib import Path

# Axis indices/signs are injected by the generator (casegen/scripts.py) ahead of
# this file when it is copied into a case; main() reads them. Importing this
# module (e.g. from the postproc CLI) does not require them.
THRESHOLD = 0.5     # percent
WINDOW = 200        # iterations to average
MIN_ITERS = 300     # minimum before checking
INTERVAL = 10       # seconds between checks
RULE = "window"     # "window" (scatter and drift over WINDOW) or "blocks" (block averages)
BLOCK_ITERS = 100   # iterations per block ("blocks" rule)
N_BLOCKS = 5        # blocks compared ("blocks" rule)
RULES = ("window", "blocks")
BLOWUP_FACTOR = 50.0    # stop when |force| exceeds this multiple of its rolling median
BLOWUP_WINDOW = 50      # rolling reference window (iterations)
STATUS_FILE = "monitor_status.json"


def _json_num(val):
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _write_status(base, payload):
    """Atomically write machine-readable outcome to <case>/monitor_status.json."""
    target = Path(base) / STATUS_FILE
    tmp = Path(base) / (STATUS_FILE + ".tmp")
    try:
        tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        os.replace(str(tmp), str(target))
    except OSError:
        try:
            target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        except OSError:
            pass


def _case_config_is_symmetric(cfg):
    """Return True/False from a case config dict, or None when it cannot tell.

    Mirrors ``rapidfoam.postproc.forces.is_symmetry_case`` (which this
    stdlib-only file cannot import): an explicit ``domain_faces`` assignment is
    authoritative; a config without one still generates a half model, because
    the generator assigns the lateral-min face to the symmetry patch. A face
    list without a symmetry face returns None so the mesh boundary decides.
    """
    if not isinstance(cfg, dict) or not cfg:
        return None
    cfg = dict(cfg)
    overrides = cfg.pop("overrides", None)
    if isinstance(overrides, dict):
        for key, value in overrides.items():
            if isinstance(value, dict) and isinstance(cfg.get(key), dict):
                merged = dict(cfg[key])
                merged.update(value)
                cfg[key] = merged
            else:
                cfg[key] = value
    faces = cfg.get("domain_faces")
    if not (isinstance(faces, dict) and faces):
        return True
    patches = cfg.get("patches")
    sym_name = "symmetry"
    if isinstance(patches, dict) and isinstance(patches.get("symmetry"), str):
        sym_name = patches["symmetry"]
    if any(str(v) == sym_name or "symmetry" in str(v).lower() for v in faces.values()):
        return True
    return None


def detect_symmetry_factor(case_dir=None):
    """Return 2.0 for a symmetry-plane (half-model) case, else 1.0.

    force.dat holds the forces on the simulated half only; multiplying by this
    factor gives the full-model values ``rapidfoam.postproc.summary`` reports.
    Reads ``<case>/case_config.json`` and falls back to the mesh boundary; when
    neither says the case is a half model, the factor is 1.0.
    """
    base = Path(case_dir) if case_dir else Path(".")
    cfg_path = base / "case_config.json"
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cfg = None
        if _case_config_is_symmetric(cfg):
            return 2.0
    boundary = base / "constant" / "polyMesh" / "boundary"
    if boundary.is_file():
        try:
            content = boundary.read_text(encoding="utf-8", errors="replace")
        except OSError:
            content = ""
        if re.search(r"\btype\s+symmetry(?:Plane)?\s*;", content):
            return 2.0
    return 1.0


def _dir_time(path):
    try:
        return float(path.name)
    except ValueError:
        return 0.0


def find_force_files(base_dir=None):
    base = Path(base_dir) if base_dir else Path(".")
    all_files = []
    forces_dir = base / "postProcessing" / "forces"
    if forces_dir.exists():
        for d in sorted(forces_dir.glob("*/"), key=_dir_time):
            f = d / "force.dat"
            if f.exists():
                all_files.append(f)
    if not all_files:
        for proc_dir in sorted(base.glob("processor*")):
            pf = proc_dir / "postProcessing" / "forces"
            if pf.exists():
                for d in sorted(pf.glob("*/"), key=_dir_time):
                    f = d / "force.dat"
                    if f.exists():
                        all_files.append(f)
                if all_files:
                    break
    return all_files


def read_forces(files, drag_idx, drag_sign, df_idx, df_sign):
    samples = {}
    if not isinstance(files, (list, tuple)):
        files = [files]
    for path in files:
        segment_started = False
        columnar_total = True
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    if line.startswith("#"):
                        low = line.lower()
                        if "total_x" in low or "total_y" in low or "total_z" in low:
                            columnar_total = True
                        elif "pressure" in low and "viscous" in low:
                            columnar_total = False
                        continue
                    parts = line.replace("(", "").replace(")", "").split()
                    if len(parts) < 10:
                        continue
                    try:
                        values = [float(v) for v in parts[:10]]
                    except ValueError:
                        continue
                    if not all(math.isfinite(v) for v in values):
                        continue
                    t = values[0]
                    t_key = round(t, 8)
                    if not segment_started:
                        samples = {k: s for k, s in samples.items() if k < t_key}
                        segment_started = True
                    if columnar_total:
                        drag_value = values[1 + drag_idx]
                        df_value = values[1 + df_idx]
                    else:
                        drag_value = values[1 + drag_idx] + values[4 + drag_idx]
                        df_value = values[1 + df_idx] + values[4 + df_idx]
                    samples[t_key] = (t, drag_value * drag_sign, df_value * df_sign)
        except OSError:
            pass
    combined = sorted(samples.values())
    return ([c[0] for c in combined], [c[1] for c in combined], [c[2] for c in combined])


def check_convergence(drags, downforces, window=WINDOW, threshold=THRESHOLD):
    if window < 2 or threshold <= 0 or not math.isfinite(threshold):
        raise ValueError("window must be >= 2 and threshold must be finite and > 0")
    if len(drags) != len(downforces):
        raise ValueError("Drag and downforce histories must have equal lengths")
    if len(drags) < window:
        window = len(drags)
    if window < 20:
        if drags and all(math.isfinite(v) for v in drags + downforces):
            return False, 100.0, 100.0, statistics.mean(drags), statistics.mean(downforces)
        return False, 100.0, 100.0, 0.0, 0.0

    d_win = drags[-window:]
    f_win = downforces[-window:]
    if not all(math.isfinite(v) for v in d_win + f_win):
        return False, 100.0, 100.0, 0.0, 0.0
    d_avg = statistics.mean(d_win)
    f_avg = statistics.mean(f_win)
    d_ref = abs(d_avg)
    # Floor downforce reference by 25% of |drag| so near-zero-lift bodies
    # (e.g. symmetric / bluff bodies) don't divide by ~0 and fail to auto-stop.
    f_ref = max(abs(f_avg), 0.25 * d_ref)
    half = window // 2
    if d_ref > 0:
        d_std_pct = statistics.stdev(d_win) / d_ref * 100.0
        d_drift_pct = abs(statistics.mean(d_win[half:]) - statistics.mean(d_win[:half])) / d_ref * 100.0
        d_pct = max(d_std_pct, d_drift_pct)
    else:
        d_pct = 100.0
    if f_ref > 0:
        f_std_pct = statistics.stdev(f_win) / f_ref * 100.0
        f_drift_pct = abs(statistics.mean(f_win[half:]) - statistics.mean(f_win[:half])) / f_ref * 100.0
        f_pct = max(f_std_pct, f_drift_pct)
    else:
        f_pct = 100.0
    return (d_pct < threshold and f_pct < threshold), d_pct, f_pct, d_avg, f_avg


def check_blocks(drags, downforces, block=BLOCK_ITERS, n_blocks=N_BLOCKS, threshold=THRESHOLD):
    """The "blocks" rule: iterative uncertainty from block averages.

    The last ``n_blocks`` blocks of ``block`` iterations are averaged one by one; the
    uncertainty is half the range of those averages, as a percentage of the mean over
    all of them (downforce floored at 25 % of |drag|, as in :func:`check_convergence`).
    Returns ``(converged, drag_pct, downforce_pct, drag_mean, downforce_mean)``: the
    means are the reported forces. Converged when both percentages are below
    ``threshold``; never before ``block * n_blocks`` samples exist.
    """
    if block < 1 or n_blocks < 2 or threshold <= 0 or not math.isfinite(threshold):
        raise ValueError("block must be >= 1, n_blocks >= 2 and threshold finite and > 0")
    if len(drags) != len(downforces):
        raise ValueError("drags and downforces must have the same length")
    span = block * n_blocks
    if len(drags) < span:
        if drags and all(math.isfinite(v) for v in drags + downforces):
            return False, 100.0, 100.0, statistics.mean(drags), statistics.mean(downforces)
        return False, 100.0, 100.0, 0.0, 0.0
    d_win = drags[-span:]
    f_win = downforces[-span:]
    if not all(math.isfinite(v) for v in d_win + f_win):
        return False, 100.0, 100.0, 0.0, 0.0
    d_avg = statistics.mean(d_win)
    f_avg = statistics.mean(f_win)
    d_ref = abs(d_avg)
    f_ref = max(abs(f_avg), 0.25 * d_ref)

    def half_range_pct(values, ref):
        if ref <= 0:
            return 100.0
        means = [statistics.mean(values[i * block:(i + 1) * block]) for i in range(n_blocks)]
        return (max(means) - min(means)) / 2.0 / ref * 100.0

    d_pct = half_range_pct(d_win, d_ref)
    f_pct = half_range_pct(f_win, f_ref)
    return (d_pct <= threshold and f_pct <= threshold), d_pct, f_pct, d_avg, f_avg


def trigger_stop(case_dir=None):
    """Modify <case>/system/controlDict to stop the solver cleanly."""
    base = Path(case_dir) if case_dir else Path(".")
    control_dict = base / "system" / "controlDict"
    if not control_dict.exists():
        return
    text = control_dict.read_text(encoding="utf-8")
    new_lines = []
    for line in text.split("\n"):
        if line.strip().startswith("stopAt"):
            new_lines.append("stopAt          writeNow;")
        else:
            new_lines.append(line)
    # Write a sibling file and rename it over controlDict: with runTimeModifiable
    # the solver re-reads controlDict while it runs, and an in-place write_text
    # can be caught half-written (truncated) by that read.
    tmp = control_dict.with_name(control_dict.name + ".rapidfoam-tmp")
    tmp.write_text("\n".join(new_lines), encoding="utf-8")
    os.replace(str(tmp), str(control_dict))


def detect_blowup(drags, downforces, factor=BLOWUP_FACTOR, window=BLOWUP_WINDOW):
    """Return (name, value, reference) when a force has blown up, else None.

    Compares the latest sample against two medians:
    1. The trailing ``window`` median — catches sudden spikes even after a
       noisy start.
    2. The full-run median — catches slow exponential blow-ups (e.g. +2 %/iter)
       that drag the short rolling median upward with them without ever
       outrunning it by ``factor``.

    The 1 N floor keeps a near-zero reference from turning numerical noise into
    a trigger. Downforce is also floored at 25 % of the drag median, as in
    :func:`check_convergence`: on a body whose lift swings through zero early in
    the run (a full car), its own median is near zero, and an ordinary lift
    swing would otherwise read as a blow-up while drag is steady. A real blow-up
    still trips, either on drag or on a lift far beyond the drag scale.
    """
    if factor <= 0 or window < 2 or len(drags) < window or len(downforces) < window:
        return None
    slices = [(drags[-window:], downforces[-window:])]
    if len(drags) > window or len(downforces) > window:
        slices.append((drags, downforces))
    for d_slice, f_slice in slices:
        drag_scale = 0.0
        for name, series in (("drag", d_slice), ("downforce", f_slice)):
            if not all(math.isfinite(v) for v in series):
                return name, float("nan"), 0.0
            value = series[-1]
            reference = statistics.median(series)
            floor = max(1.0, 0.25 * drag_scale) if name == "downforce" else 1.0
            if abs(value) > factor * max(abs(reference), floor):
                return name, value, reference
            if name == "drag":
                drag_scale = abs(reference)
    return None


def monitor(case_dir=None, interval=INTERVAL, min_iters=MIN_ITERS, threshold=THRESHOLD,
            window=WINDOW, blowup_factor=BLOWUP_FACTOR, blowup_window=BLOWUP_WINDOW,
            drag_idx=2, drag_sign=-1.0, df_idx=1, df_sign=-1.0,
            drag_axis=None, df_axis=None, symmetry_factor=None,
            rule=RULE, block_iters=BLOCK_ITERS, n_blocks=N_BLOCKS):
    """Poll forces until convergence, divergence, or Ctrl-C.

    Returns True on convergence and False when the divergence guard fired.
    ``drag_idx``/``drag_sign``/``df_idx``/``df_sign`` default to the FSAE
    convention (drag -z, downforce -y); the generated case script and the
    postproc CLI both pass explicit values. ``drag_axis``/``df_axis`` are only
    used for the banner. A ``blowup_factor`` <= 0 disables the divergence guard.
    ``rule`` "blocks" replaces the window test by :func:`check_blocks` (``threshold``
    then bounds the block-average uncertainty; ``window`` is unused).

    Forces are reported (log lines and ``monitor_status.json``) for the full
    model: the half-model force.dat values times ``symmetry_factor``, which is
    detected from the case (:func:`detect_symmetry_factor`) when None. The
    convergence/divergence decisions use relative values and do not depend on it.
    """
    base = Path(case_dir) if case_dir else Path(".")
    if interval <= 0 or not math.isfinite(interval) or min_iters < 1 or window < 2:
        raise ValueError("interval must be finite and > 0, min_iters >= 1, and window >= 2")
    if threshold <= 0 or not math.isfinite(threshold):
        raise ValueError("threshold must be finite and > 0")
    if not math.isfinite(blowup_factor):
        raise ValueError("blowup_factor must be finite")
    if blowup_window < 2:
        raise ValueError("blowup_window must be >= 2")
    if rule not in RULES:
        raise ValueError("rule must be one of %s" % (RULES,))
    if rule == "blocks" and (block_iters < 1 or n_blocks < 2):
        raise ValueError("block_iters must be >= 1 and n_blocks >= 2")
    if symmetry_factor is None:
        symmetry_factor = detect_symmetry_factor(base)
    symmetry_factor = float(symmetry_factor)
    if not math.isfinite(symmetry_factor) or symmetry_factor <= 0:
        raise ValueError("symmetry_factor must be finite and > 0")

    # Clear any stale outcome sentinel from an earlier run in this case directory.
    try:
        (base / STATUS_FILE).unlink()
    except OSError:
        pass

    print("  Convergence monitor started")
    if rule == "blocks":
        print("    Rule: block averages | Threshold: +/-%s%% over %s blocks of %s iters | Min: %s iters"
              % (threshold, n_blocks, block_iters, min_iters))
    else:
        print("    Threshold: +/-%s%% | Window: %s iters | Min: %s iters"
              % (threshold, window, min_iters))
    print("    Check interval: %ss" % interval)
    if drag_axis and df_axis:
        print("    Drag axis: %s | Downforce axis: %s" % (drag_axis, df_axis))
    if blowup_factor > 0:
        print("    Divergence guard: |force| > %sx rolling/run median" % blowup_factor)
    if symmetry_factor != 1.0:
        print("    Symmetry plane: forces reported for the full model (x%g)" % symmetry_factor)
    print()
    sys.stdout.flush()

    while True:
        time.sleep(interval)

        files = find_force_files(base)
        if not files:
            continue

        times, drags, downforces = read_forces(files, drag_idx, drag_sign, df_idx, df_sign)

        blowup = detect_blowup(
            drags, downforces, factor=blowup_factor, window=blowup_window
        )
        if blowup is not None:
            name, value, reference = blowup
            print()
            print("  DIVERGING at iteration %d: %s = %.4g N (reference median %.4g N)"
                  % (len(times), name, value * symmetry_factor, reference * symmetry_factor))
            print("  -> Triggering solver stop (writeNow) to preserve the state...")
            print("     Next: check the mesh (read_forces.py --mesh) and the y+ tail;")
            print("     if quality is fine, try simple.nNonOrthogonalCorrectors 3,")
            print("     then relaxation.equations.U 0.6, then div_U upwind.")
            sys.stdout.flush()
            _write_status(base, {
                "status": "diverged",
                "iteration": len(times),
                "trigger": name,
                "value": _json_num(value * symmetry_factor),
                "reference": _json_num(reference * symmetry_factor),
                "symmetry_factor": symmetry_factor,
                "blowup_factor": _json_num(blowup_factor),
                "blowup_window": int(blowup_window),
            })
            trigger_stop(base)
            print("  -> Done. Solver will write current state and exit.")
            sys.stdout.flush()
            return False

        if len(times) < min_iters:
            continue

        if rule == "blocks":
            converged, d_pct, f_pct, d_avg, f_avg = check_blocks(
                drags, downforces, block=block_iters, n_blocks=n_blocks, threshold=threshold
            )
        else:
            converged, d_pct, f_pct, d_avg, f_avg = check_convergence(
                drags, downforces, window=window, threshold=threshold
            )

        n = len(times)
        # Full-model values for reporting only; the decision above used raw data.
        d_avg = d_avg * symmetry_factor
        f_avg = f_avg * symmetry_factor
        status = "OK" if converged else ".."
        print("  [%s] iter %5d | drag: %8.3f N (+/-%.3f%%) | df: %8.3f N (+/-%.3f%%)"
              % (status, n, d_avg, d_pct, f_avg, f_pct))
        sys.stdout.flush()

        if converged:
            ld = abs(f_avg / d_avg) if d_avg != 0 else 0
            print()
            print("  CONVERGED at iteration %d" % n)
            print("    Drag:      %.3f N (+/-%.3f%%)" % (d_avg, d_pct))
            print("    Downforce: %.3f N (+/-%.3f%%)" % (f_avg, f_pct))
            print("    L/D:       %.3f" % ld)
            print()
            print("  -> Triggering solver stop (writeNow)...")
            sys.stdout.flush()
            payload = {
                "status": "converged",
                "iteration": n,
                "drag_N": _json_num(d_avg),
                "downforce_N": _json_num(f_avg),
                "symmetry_factor": symmetry_factor,
                "drag_pct": _json_num(d_pct),
                "downforce_pct": _json_num(f_pct),
                "threshold": _json_num(threshold),
                "window": int(window),
            }
            if rule == "blocks":
                payload.update({"rule": "blocks", "block_iters": int(block_iters), "n_blocks": int(n_blocks)})
            _write_status(base, payload)
            trigger_stop(base)
            print("  -> Done. Solver will write current state and exit.")
            sys.stdout.flush()
            return True


def main():
    g = globals()
    monitor(
        interval=g.get("CFG_INTERVAL", INTERVAL),
        min_iters=g.get("CFG_MIN_ITERS", MIN_ITERS),
        threshold=g.get("CFG_THRESHOLD", THRESHOLD),
        window=g.get("CFG_WINDOW", WINDOW),
        blowup_factor=g.get("CFG_BLOWUP_FACTOR", BLOWUP_FACTOR),
        blowup_window=g.get("CFG_BLOWUP_WINDOW", BLOWUP_WINDOW),
        rule=g.get("CFG_RULE", RULE),
        block_iters=g.get("CFG_BLOCK_ITERS", BLOCK_ITERS),
        n_blocks=g.get("CFG_N_BLOCKS", N_BLOCKS),
        drag_idx=DRAG_IDX,      # noqa: F821  (injected by the generator)
        drag_sign=DRAG_SIGN,    # noqa: F821
        df_idx=DF_IDX,          # noqa: F821
        df_sign=DF_SIGN,        # noqa: F821
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
