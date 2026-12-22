"""Remote cluster case inventory.

Uploaded and executed on the cluster by ``web.ssh_client`` to summarise every
case in ``<repo>/cases`` (metadata, status, latest forces). Run as a script:
``python3 remote_cases.py <repo>``; it prints the results between
``__CASE_JSON_START__``/``__CASE_JSON_END__`` markers.
"""

import datetime
import json
import math
import re
import statistics
import sys
from pathlib import Path

AXIS_MAP = {"x": 0, "y": 1, "z": 2}
def parse_axis(axis_str):
    s = str(axis_str).strip().lower()
    sign = -1.0 if s.startswith("-") else 1.0
    idx = AXIS_MAP.get(s.lstrip("+-"), 0)
    return idx, sign

def monitor_outcome(case_dir):
    """"diverged" / "converged" from the convergence monitor, else None.

    Mirrors postproc.summary.monitor_status_from_texts: monitor_status.json
    first, then the monitor log. A divergence-guard stop still ends simpleFoam
    with "End", so without this a diverged run would be listed as completed.
    """
    try:
        raw = json.loads((case_dir / "monitor_status.json").read_text(encoding="utf-8"))
        if isinstance(raw, dict) and raw.get("status") in ("diverged", "converged"):
            return raw["status"]
    except Exception:
        pass
    tail = read_tail(case_dir / "log.convergenceMonitor", 65536)
    if "DIVERGING at iteration" in tail:
        return "diverged"
    if "CONVERGED at iteration" in tail:
        return "converged"
    return None

def read_tail(fpath, max_bytes=8192):
    try:
        sz = fpath.stat().st_size
        with open(str(fpath), "rb") as f:
            if sz > max_bytes:
                f.seek(sz - max_bytes)
            return f.read().decode("utf-8", errors="replace")
    except Exception:
        return ""


# The force reading and stop rules below mirror runtime/convergence_monitor.py, which
# this file cannot import: it is sent to the cluster on its own.
# tests/test_remote_cases.py checks that the two agree.

def dir_time(path):
    try:
        return float(path.name)
    except ValueError:
        return 0.0


def find_force_files(case_dir):
    """force.dat of every run segment in time order; from a processor directory if need be."""
    bases = [case_dir] + sorted(case_dir.glob("processor*"))
    for base in bases:
        dirs = sorted((base / "postProcessing" / "forces").glob("*/"), key=dir_time)
        files = [p / "force.dat" for p in dirs if (p / "force.dat").is_file()]
        if files:
            return files
    return []


def read_forces(files, drag_idx, drag_scale, df_idx, df_scale):
    """``(times, drags, downforces)``; a restarted segment replaces the rows it re-ran."""
    samples = {}
    for path in files:
        segment_started = False
        columnar_total = True
        try:
            with open(str(path), encoding="utf-8", errors="replace") as f:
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
                    parts = line.replace("(", " ").replace(")", " ").split()
                    if len(parts) < 10:
                        continue
                    try:
                        values = [float(v) for v in parts[:10]]
                    except ValueError:
                        continue
                    # A blown-up run can write nan/inf; skip such rows (json.dumps would
                    # emit NaN, which the Studio API cannot return, failing the whole list).
                    if not all(math.isfinite(v) for v in values):
                        continue
                    t = round(values[0], 8)
                    if not segment_started:
                        samples = {k: s for k, s in samples.items() if k < t}
                        segment_started = True
                    drag = values[1 + drag_idx]
                    downforce = values[1 + df_idx]
                    if not columnar_total:
                        drag += values[4 + drag_idx]
                        downforce += values[4 + df_idx]
                    samples[t] = (values[0], drag * drag_scale, downforce * df_scale)
        except OSError:
            pass
    rows = sorted(samples.values())
    return [r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows]


def monitor_settings(mon):
    """The case's convergence-monitor rule and limits (threshold in percent)."""
    out = {"rule": "window", "window": 200, "threshold": 0.5, "block_iters": 100, "n_blocks": 5}
    if mon.get("rule") in ("window", "blocks"):
        out["rule"] = mon["rule"]
    for key, kind in (("window", int), ("threshold", float), ("block_iters", int), ("n_blocks", int)):
        try:
            out[key] = kind(mon.get(key, out[key]))
        except (TypeError, ValueError):
            pass
    return out


def force_summary(drags, downforces, monitor):
    """``(converged, mean drag, mean downforce)`` by the rule the case's monitor used."""
    blocks = monitor["rule"] == "blocks" and monitor["block_iters"] >= 1 and monitor["n_blocks"] >= 2
    if blocks:
        window = monitor["block_iters"] * monitor["n_blocks"]
        too_short = len(drags) < window
    else:
        window = min(max(monitor["window"], 2), len(drags))
        too_short = window < 20
    if too_short:
        return False, statistics.mean(drags), statistics.mean(downforces)

    d_win = drags[-window:]
    f_win = downforces[-window:]
    d_avg = statistics.mean(d_win)
    f_avg = statistics.mean(f_win)
    d_ref = abs(d_avg)
    f_ref = max(abs(f_avg), 0.25 * d_ref)

    def spread_pct(values, ref):
        if ref <= 0:
            return 100.0
        if blocks:
            size = monitor["block_iters"]
            means = [statistics.mean(values[i:i + size]) for i in range(0, window, size)]
            return (max(means) - min(means)) / 2.0 / ref * 100.0
        half = window // 2
        drift = abs(statistics.mean(values[half:]) - statistics.mean(values[:half]))
        return max(statistics.stdev(values), drift) / ref * 100.0

    worst = max(spread_pct(d_win, d_ref), spread_pct(f_win, f_ref))
    limit = monitor["threshold"]
    return (worst <= limit if blocks else worst < limit), d_avg, f_avg


def main(argv):
    """Summarise every case under ``<argv[1]>/cases`` and print the JSON payload."""
    repo = Path(argv[1] if len(argv) > 1 else ".")
    cases_dir = repo / "cases"

    results = []
    if cases_dir.is_dir():
        for d in sorted(cases_dir.iterdir()):
            if not d.is_dir() or d.name.startswith("."):
                continue
            cname = d.name
            st = d.stat()
            mtime = st.st_mtime
            mtime_str = datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")

            # Config
            cfg_file = d / "case_config.json"
            if not cfg_file.is_file():
                cfg_file = repo / "configs" / (cname + ".json")

            fidelity = "standard"
            velocity = "16.67"
            direction = "-z"
            n_procs = 32
            stl_name = "--"
            drag_idx, drag_sign = 2, -1.0
            df_idx, df_sign = 1, -1.0
            is_sym = False
            monitor = monitor_settings({})

            if cfg_file.is_file():
                try:
                    with open(str(cfg_file), encoding="utf-8") as f:
                        cd = json.load(f)
                        fidelity = cd.get("fidelity", "standard")
                        v_val = cd.get("flow", {}).get("velocity", 16.67)
                        velocity = f"{v_val:.1f}" if isinstance(v_val, (int, float)) else str(v_val)
                        direction = cd.get("flow", {}).get("direction", "-z")
                        n_procs = cd.get("parallel", {}).get("n_procs", 32)
                        stls = cd.get("stl_files", [])
                        if stls:
                            stl_name = Path(stls[0]).name
                        outputs = cd.get("outputs", {})
                        if "drag_axis" in outputs:
                            drag_idx, drag_sign = parse_axis(outputs["drag_axis"])
                        if "downforce_axis" in outputs:
                            df_idx, df_sign = parse_axis(outputs["downforce_axis"])
                        mon = dict(cd.get("monitor") or {})
                        overrides = cd.get("overrides") or {}
                        if isinstance(overrides, dict) and isinstance(overrides.get("monitor"), dict):
                            mon.update(overrides["monitor"])
                        monitor = monitor_settings(mon)
                        faces = cd.get("domain_faces")
                        if not faces:
                            # No explicit faces: the generator defaults the lateral-min
                            # face to symmetry, so the case is a half-model.
                            is_sym = True
                        elif any("symmetry" in str(v).lower() for v in faces.values()):
                            is_sym = True
                except Exception:
                    pass

            if not is_sym:
                boundary = d / "constant" / "polyMesh" / "boundary"
                if boundary.is_file():
                    try:
                        pattern = r"\btype\s+symmetry(?:Plane)?\s*;"
                        if re.search(pattern, boundary.read_text(encoding="utf-8", errors="replace")):
                            is_sym = True
                    except Exception:
                        pass

            sym_scale = 2.0 if is_sym else 1.0

            # Read forces
            force_files = find_force_files(d)
            has_forces = len(force_files) > 0
            latest_iter = None
            converged = False
            downforce_val = None
            drag_val = None
            ld_val = None

            times, drags, downforces = read_forces(force_files, drag_idx, drag_sign * sym_scale,
                                                   df_idx, df_sign * sym_scale)
            if times:
                latest_iter = int(times[-1])
                converged, d_avg, f_avg = force_summary(drags, downforces, monitor)
                downforce_val = round(f_avg, 2)
                drag_val = round(d_avg, 2)
                ld_val = round(f_avg / d_avg, 2) if abs(d_avg) > 1e-3 else None

            # Check logs and status
            status = "Generated"
            log_simple = d / "log.simpleFoam"
            log_snappy = d / "log.snappyHexMesh"
            log_layering = d / "log.snappyHexMesh.layering"
            two_pass = (d / "system" / "snappyHexMeshDict_layering").is_file()
            has_post_mesh_log = any(
                (d / name).is_file()
                for name in ("log.checkMesh", "log.reconstructParMesh", "log.potentialFoam")
            )
            has_residuals = log_simple.is_file()
            has_mesh = (d / "constant" / "polyMesh" / "points").is_file()
            fatal_markers = ("FOAM FATAL", "Fatal error", "FOAM aborting",
                             "sigFpe", "SIGFPE", "Floating point exception")

            if log_simple.is_file():
                tail = read_tail(log_simple)
                if "End" in tail or "Finalising parallel run" in tail:
                    status = "Converged" if converged else "Completed"
                elif any(err in tail for err in fatal_markers):
                    status = "Failed"
                else:
                    status = "Solving"
            elif log_layering.is_file():
                # Two-pass meshing Pass 2 is authoritative once it starts.
                tail = read_tail(log_layering)
                if "End" in tail or "Finalising parallel run" in tail:
                    status = "Meshed"
                elif any(err in tail for err in fatal_markers):
                    status = "Failed"
                else:
                    status = "Meshing"
            elif log_snappy.is_file():
                tail = read_tail(log_snappy)
                if any(err in tail for err in fatal_markers):
                    status = "Failed"
                elif "End" in tail or "Finalising parallel run" in tail:
                    # In two-pass mode, Pass 1 finishing before Pass 2 / post-mesh starts
                    # means meshing is still in progress rather than complete.
                    status = "Meshing" if (two_pass and not has_post_mesh_log) else "Meshed"
                else:
                    status = "Meshing"
            elif has_mesh:
                status = "Meshed"

            if monitor_outcome(d) == "diverged":
                status = "Diverged"
                converged = False

            is_running_loc = (d / ".running_location").is_file()

            # Use the newest activity timestamp (directory or log files) so the
            # server can reliably distinguish an actively running case from a
            # stalled one even though the directory mtime does not change while
            # an existing log file is being appended to.
            activity = st.st_mtime
            for lf in (
                log_simple,
                log_snappy,
                log_layering,
                d / "log.checkMesh",
                d / "log.reconstructParMesh",
                d / "log.potentialFoam",
            ):
                try:
                    if lf.is_file():
                        activity = max(activity, lf.stat().st_mtime)
                except OSError:
                    pass
            mtime = activity
            mtime_str = datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")

            results.append({
                "name": cname,
                "modified": mtime_str,
                "modified_ts": mtime,
                "status": status,
                "fidelity": fidelity,
                "velocity": velocity,
                "direction": direction,
                "n_procs": n_procs,
                "stl_name": stl_name,
                "has_forces": has_forces,
                "has_residuals": has_residuals,
                "has_mesh": has_mesh,
                "latest_iter": latest_iter,
                "converged": converged,
                "downforce": downforce_val,
                "drag": drag_val,
                "ld_ratio": ld_val,
                "is_running_loc": is_running_loc,
            })

    print("__CASE_JSON_START__" + json.dumps(results) + "__CASE_JSON_END__")


if __name__ == "__main__":
    # Guarded so importing this module (e.g. to locate the file for upload)
    # never scans the importer's filesystem or prints to its stdout.
    main(sys.argv)
