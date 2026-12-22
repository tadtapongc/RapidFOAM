"""Shell script writers.

Generates: Allrun.parallel, Allrun, Allclean, run.sh (SLURM), convergence_monitor.py,
layer_summary.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from rapidfoam.core import caseconfig
from rapidfoam.core.axes import parse_axis
from rapidfoam.core.faces import face_assignments, ground_belt_patch, ground_upstream_patch, patch_role
from rapidfoam.core.hostlist import hostlist_value

MONITOR_CLEANUP = """\
stop_monitor() {
    if [ -n "${MONITOR_PID:-}" ]; then
        kill "$MONITOR_PID" 2>/dev/null || true
        wait "$MONITOR_PID" 2>/dev/null || true
        MONITOR_PID=
    fi
}
trap stop_monitor EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
"""

# Restore stopAt in case the convergence monitor changed it on a previous run.
# Shared by the local Allrun/Allrun.parallel templates.
STOPAT_RESTORE = """\
# Restore stopAt in case convergence monitor changed it on a previous run
if [ -f system/controlDict ]; then
    sed -i 's/stopAt.*writeNow/stopAt          endTime/' system/controlDict
fi"""

# Preserve snappyHexMesh's layer fields (nSurfaceLayers + thickness) before the
# processor directories are removed, so the first-layer coverage metric
# (postproc/layerfields.py) can read them. Plain copies, no OpenFOAM utility;
# a case without the fields is simply skipped. Each field's polyMesh/boundary goes
# with it: a patch written as "uniform N" carries no face count of its own.
PRESERVE_LAYER_FIELDS = """\
# Preserve snappy layer fields for the first-layer coverage metric. Fields and
# summary of an earlier mesh are removed first so they can never describe this one.
rm -rf meshDiagnostics
mkdir -p meshDiagnostics
for d in constant 0 processor*/constant processor*/0 processor*; do
    if [ -f "$d/nSurfaceLayers" ]; then
        name=$(echo "$d" | sed 's|/|_|g')
        mkdir -p "meshDiagnostics/$name"
        cp "$d/nSurfaceLayers" "$d/thickness" "$d/thicknessFraction" "meshDiagnostics/$name/" 2>/dev/null || true
        case "$d" in
            processor*) mesh="${d%%/*}/constant/polyMesh" ;;
            *) mesh="constant/polyMesh" ;;
        esac
        cp "$mesh/boundary" "meshDiagnostics/$name/" 2>/dev/null || true
    fi
done
# Summarise them into meshDiagnostics/first_layer.json (a few kB) for the Studio and
# evaluation; the fields themselves reach 100-330 MB. Never fails the job.
python3 ./layer_summary.py meshDiagnostics > log.layerSummary 2>&1 || true"""


def _write_script(path: Path, content: str) -> None:
    """Write script file with executable permission."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(content)
    path.chmod(0o755)


def _runtime_script_path(filename: str) -> Path:
    """Locate a standalone runtime helper script in both source and frozen bundles."""
    direct = Path(__file__).resolve().parents[1] / "runtime" / filename
    if direct.is_file():
        return direct
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "rapidfoam" / "runtime" / filename
        if bundled.is_file():
            return bundled
    return direct


def _layer_summary_script() -> str:
    """Return the standalone first-layer summary script.

    The canonical source is ``rapidfoam/runtime/layer_summary.py``, copied verbatim
    behind a one-line provenance comment (it needs no case constants).
    """
    source_path = _runtime_script_path("layer_summary.py")
    source = source_path.read_text(encoding="utf-8")
    shebang, _, body = source.partition("\n")
    return f"{shebang}\n# Generated from rapidfoam.runtime.layer_summary - do not edit in place.\n{body}"


def _convergence_monitor_script(cfg: dict[str, Any]) -> str:
    """Return the standalone monitor with this case's axis & monitor constants.

    The canonical source is ``rapidfoam/runtime/convergence_monitor.py``; the
    generated file is that source prefixed with the case's DRAG/DF axis and
    configured monitor thresholds. No AST rewriting is involved.
    """
    drag_vec = parse_axis(cfg["outputs"]["drag_axis"])
    df_vec = parse_axis(cfg["outputs"]["downforce_axis"])
    drag_idx = next(i for i, v in enumerate(drag_vec) if v != 0)
    drag_sign = int(drag_vec[drag_idx])
    df_idx = next(i for i, v in enumerate(df_vec) if v != 0)
    df_sign = int(df_vec[df_idx])

    mon = cfg.get("monitor", {})
    if not isinstance(mon, dict):
        mon = {}
    threshold = float(mon.get("threshold", 0.5))
    window = int(mon.get("window", 200))
    min_iters = int(mon.get("min_iters", 300))
    interval = float(mon.get("interval", 10))
    blowup_factor = float(mon.get("blowup_factor", 50.0))
    blowup_window = int(mon.get("blowup_window", 50))
    rule = str(mon.get("rule", "window"))

    source_path = _runtime_script_path("convergence_monitor.py")
    source = source_path.read_text(encoding="utf-8")
    header = (
        "# Generated from rapidfoam.runtime.convergence_monitor - do not edit in place.\n"
        f"DRAG_IDX = {drag_idx}\n"
        f"DRAG_SIGN = {drag_sign}\n"
        f"DF_IDX = {df_idx}\n"
        f"DF_SIGN = {df_sign}\n"
        f"CFG_THRESHOLD = {threshold:g}\n"
        f"CFG_WINDOW = {window}\n"
        f"CFG_MIN_ITERS = {min_iters}\n"
        f"CFG_INTERVAL = {interval:g}\n"
        f"CFG_BLOWUP_FACTOR = {blowup_factor:g}\n"
        f"CFG_BLOWUP_WINDOW = {blowup_window}\n"
    )
    if rule == "blocks":
        header += (
            'CFG_RULE = "blocks"\n'
            f"CFG_BLOCK_ITERS = {int(mon.get('block_iters', 100))}\n"
            f"CFG_N_BLOCKS = {int(mon.get('n_blocks', 5))}\n"
        )
    header += "\n"
    return header + source


def write_scripts(cfg: dict[str, Any], case_dir: Path) -> None:
    """Write all execution scripts."""
    n = cfg["parallel"]["n_procs"]
    case_name = cfg["case_name"]
    slurm = cfg.get("slurm", {})
    end_time = cfg["solver"]["end_time"]

    # ----- SLURM settings with good defaults for CU e-Science -----
    # ``or``: an explicit null means "use the default", never the text "None".
    qos = slurm.get("qos") or "cu_hpc"
    partition = slurm.get("partition") or "cpu"
    nodes = slurm.get("nodes", 1)
    time_limit = slurm.get("time") or "auto"
    if time_limit.strip().lower() == "auto":  # normally already resolved by the fidelity preset
        time_limit = "04:00:00"
    mem_per_cpu = slurm.get("mem_per_cpu") or "2G"
    cpus_per_task = slurm.get("cpus_per_task", 1)
    openfoam_module = slurm.get("openfoam_module", None)
    openfoam_source = slurm.get(
        "openfoam_source",
        "$HOME/OpenFOAM/OpenFOAM-v2606/etc/bashrc"
    )

    # ---- Surface integrity check (surfaceCheck) ----
    # Runs before meshing so the report exists for the Studio. surfaceCheck
    # always exits 0, so enforcement gates on its log; when
    # surface_check.enforce is off the run is report-only and never aborts.
    # A symmetry half model is open along the cut, so closure is only required
    # when no symmetry boundary is assigned. Use the resolved face assignment
    # (not just symmetry_plane) so an explicit symmetry face without a plane
    # coordinate is still recognised.
    surface_check = cfg.get("surface_check", {})
    if not isinstance(surface_check, dict):
        surface_check = {}
    surface_enabled = bool(surface_check.get("enabled", True))
    surface_enforce = bool(surface_check.get("enforce", False))
    surface_self_flag = " -checkSelfIntersection" if surface_check.get("check_self_intersection", True) else ""
    faces = face_assignments(cfg)
    patches = cfg.get("patches", {})
    is_symmetry = any(patch_role(patches, name) == "symmetry" for name in faces.values())
    allow_open = bool(surface_check.get("allow_open", False)) or is_symmetry
    split_parts = [
        label for label, active in (
            ("upstream slip", bool(ground_upstream_patch(cfg))),
            ("moving belt", bool(ground_belt_patch(cfg))),
        ) if active
    ]
    has_split_ground = bool(split_parts) and patches.get("ground") in set(faces.values())
    allrun_split_ground = (
        "runApplication topoSet\nrunApplication createPatch -overwrite\n"
        if has_split_ground
        else ""
    )
    slurm_split_ground = (
        f'\necho ">>> Splitting ground patch ({", ".join(split_parts)})"\n'
        "topoSet > log.topoSet 2>&1\n"
        "createPatch -overwrite > log.createPatch 2>&1\n"
        if has_split_ground
        else ""
    )

    if surface_enforce:
        open_gate = "" if allow_open else """
if grep -q "Surface is not closed" log.surfaceCheck; then
    echo "ERROR: surface is not closed (leaking geometry). Supply a watertight STL or set surface_check.allow_open (see log.surfaceCheck)." >&2
    exit 1
fi"""
        open_note = "# Open surface allowed (symmetry half model / allow_open)." if allow_open else ""
        # Total over all surfaces, the same limit postproc.surfacecheck applies to the report.
        max_illegal = caseconfig.surface_policy(cfg).get("max_illegal_triangles", 0)
        surface_tail = f"""
if grep -q "Surface is self-intersecting at" log.surfaceCheck; then
    echo "ERROR: surface is self-intersecting - repair the CAD (see log.surfaceCheck)." >&2
    exit 1
fi
if grep -Eo "Surface has [0-9]+ illegal triangles" log.surfaceCheck | awk -v max={max_illegal} '{{ total += $3 }} END {{ exit !(total > max) }}'; then
    echo "ERROR: surfaces have more than {max_illegal} illegal triangles in total (surface_check.max_illegal_triangles) - repair the CAD (see log.surfaceCheck)." >&2
    exit 1
fi{open_gate}
{open_note}
"""
    else:
        surface_tail = (
            '\necho "Surface check: report-only (surface_check.enforce is off) - '
            'see log.surfaceCheck."\n'
        )

    surface_block = "" if not surface_enabled else f"""
# --- Surface integrity check (surfaceCheck) ---
: > log.surfaceCheck
for stl in constant/triSurface/*.stl; do
    echo "surfaceCheck: $stl" >> log.surfaceCheck
    surfaceCheck{surface_self_flag} "$stl" >> log.surfaceCheck 2>&1
done{surface_tail}
"""

    # ---- Invalid-cell guard (after checkMesh, before the solve) ----
    # A mesh with zero- or negative-volume cells gives no valid result
    # (postproc.summary.mesh_fatal_issues), whether or not the solver happens to
    # survive it, so stop before spending the solve. checkMesh itself exits 0.
    mesh_check = cfg.get("mesh_check", {})
    if not isinstance(mesh_check, dict):
        mesh_check = {}
    invalid_cell_guard = "" if not bool(mesh_check.get("stop_on_invalid_cells", True)) else """
if grep -qs "Zero or negative cell volume" log.checkMesh; then
    echo "ERROR: checkMesh found zero- or negative-volume cells - no valid result is possible on this mesh. Stopping before the solver (see log.checkMesh; turn off with mesh_check.stop_on_invalid_cells)." >&2
    exit 1
fi"""

    reconstruct_mode = str(cfg.get("solver", {}).get("reconstruct", "latest") or "latest").strip().lower()
    mon_cfg = cfg.get("monitor", {})
    fail_on_divergence = bool(mon_cfg.get("fail_on_divergence", True)) if isinstance(mon_cfg, dict) else True

    divergence_check_block = "" if not fail_on_divergence else """\
if [ "$SOLVER_STATUS" -eq 0 ] && [ -f monitor_status.json ] && grep -q '"diverged"' monitor_status.json; then
    echo "ERROR: Divergence guard stopped the solve (see monitor_status.json and log.convergenceMonitor)." >&2
    SOLVER_STATUS=2
fi

"""

    # solver.reconstruct = "none" deletes the decomposed fields after a finished run. A run
    # counts as finished when it reached endTime or the convergence monitor stopped it; any
    # other clean exit (someone set stopAt writeNow), or an end time that cannot be read,
    # keeps processor*/, so the run can be restarted or reconstructed (a stopped Ahmed `fine` run lost 23 h of solve, 2026-12-07).
    keep_on_early_stop = """\
    LAST_TIME=$(ls -1 processor0 2>/dev/null | grep -E '^[0-9.eE+-]+$' | sort -g | tail -n 1)
    END_TIME=$(awk '$1 == "endTime" { gsub(";", "", $2); print $2; exit }' system/controlDict)
    if grep -qs '"converged"' monitor_status.json \\
            || { [ -n "$END_TIME" ] && [ -n "$LAST_TIME" ] \\
                 && awk -v t="$LAST_TIME" -v e="$END_TIME" 'BEGIN { exit !(t + 0 >= e + 0) }'; }; then
        rm -rf processor*
    else
        echo ">>> Stopped at time ${LAST_TIME:-?} of ${END_TIME:-?}, not by the convergence monitor:" \\
             "keeping processor*/ so the run can be restarted or reconstructed."
    fi"""
    if reconstruct_mode == "none":
        allrun_reconstruct = f"""\
# Skipping reconstructPar (solver.reconstruct = "none"; postProcessing/ preserved)
if [ "$SOLVER_STATUS" -eq 0 ] && [ -d postProcessing ]; then
{keep_on_early_stop}
fi"""
        slurm_reconstruct = f"""\
echo ">>> Skipping reconstructPar (solver.reconstruct = none)"
RECONSTRUCTION_ATTEMPTED=1
if [ "$SOLVER_STATUS" -eq 0 ] && [ -d postProcessing ]; then
{keep_on_early_stop}
fi"""
    elif reconstruct_mode == "latest":
        allrun_reconstruct = """\
# Reconstruct latest time only (solver.reconstruct = "latest")
if runApplication reconstructPar -latestTime; then
    rm -rf processor*
else
    echo "Reconstruction failed; processor results have been preserved." >&2
    [ "$SOLVER_STATUS" -ne 0 ] || SOLVER_STATUS=1
fi"""
        slurm_reconstruct = """\
echo ">>> Reconstructing latest time"
RECONSTRUCTION_ATTEMPTED=1
if reconstructPar -latestTime > log.reconstructPar 2>&1; then
    rm -rf processor*
else
    echo ">>> Reconstruction failed; preserving processor results." >&2
    PRESERVE_PROCESSORS=1
    [ "$SOLVER_STATUS" -ne 0 ] || SOLVER_STATUS=1
fi"""
    else:
        allrun_reconstruct = """\
# Always reconstruct (even if solver was interrupted)
if runApplication reconstructPar; then
    rm -rf processor*
else
    echo "Reconstruction failed; processor results have been preserved." >&2
    [ "$SOLVER_STATUS" -ne 0 ] || SOLVER_STATUS=1
fi"""
        slurm_reconstruct = """\
echo ">>> Reconstructing results"
RECONSTRUCTION_ATTEMPTED=1
if reconstructPar > log.reconstructPar 2>&1; then
    rm -rf processor*
else
    echo ">>> Reconstruction failed; preserving processor results." >&2
    PRESERVE_PROCESSORS=1
    [ "$SOLVER_STATUS" -ne 0 ] || SOLVER_STATUS=1
fi"""

    # ---- layer_summary.py (self-contained, run after meshing) ----
    _write_script(case_dir / "layer_summary.py", _layer_summary_script())

    # ---- convergence_monitor.py (self-contained) ----
    _write_script(
        case_dir / "convergence_monitor.py",
        _convergence_monitor_script(cfg),
    )

    # ---- Allrun.parallel ----
    _write_script(case_dir / "Allrun.parallel", f"""\
#!/bin/bash
set -e
cd "${{0%/*}}" || exit
. ${{WM_PROJECT_DIR:?}}/bin/tools/RunFunctions
{MONITOR_CLEANUP}

echo "Case: $(basename "$PWD") | Cores: {n} | Iters: {end_time}"

{STOPAT_RESTORE}

# Configure Open MPI to use node-local storage for shared memory backing files
if [ -d "/dev/shm" ] && [ -w "/dev/shm" ]; then
    export OMPI_MCA_orte_tmpdir_base="/dev/shm"
    export OMPI_MCA_pmix_server_tmpdir="/dev/shm"
elif [ -d "/tmp" ] && [ -w "/tmp" ]; then
    export OMPI_MCA_orte_tmpdir_base="/tmp"
    export OMPI_MCA_pmix_server_tmpdir="/tmp"
fi
export OMPI_MCA_shmem_mmap_enable_nfs_warning=0
{surface_block}
# Mesh
runApplication surfaceFeatureExtract
runApplication blockMesh
runApplication decomposePar
runParallel snappyHexMesh -overwrite -noFunctionObjects
if [ -f system/snappyHexMeshDict_layering ]; then
    runParallel -s layering snappyHexMesh -overwrite -noFunctionObjects -dict system/snappyHexMeshDict_layering
fi
runParallel checkMesh -allGeometry -allTopology -noFunctionObjects
{PRESERVE_LAYER_FIELDS}{invalid_cell_guard}
runApplication reconstructParMesh -constant
rm -rf processor*
{allrun_split_ground}runApplication renumberMesh -overwrite -noFunctionObjects

# Solve
runApplication -s solver decomposePar
# potentialFoam only initialises the flow field; a failure is non-fatal but is
# surfaced so a poor start field is not later mistaken for a solver problem.
if ! runParallel -s potential potentialFoam -noFunctionObjects; then
    echo "WARNING: potentialFoam failed (see log.potentialFoam) — continuing with the default initial field." >&2
fi

# Start convergence monitor in background (auto-stops solver when converged)
python3 ./convergence_monitor.py > log.convergenceMonitor 2>&1 &
MONITOR_PID=$!

SOLVER_STATUS=0
runParallel simpleFoam || SOLVER_STATUS=$?

# Stop monitor if still running
stop_monitor

{divergence_check_block}{allrun_reconstruct}

[ "$SOLVER_STATUS" -ne 0 ] || echo "Done. Results in $(pwd)"
exit "$SOLVER_STATUS"
""")

    # ---- Allrun (serial) ----
    _write_script(case_dir / "Allrun", f"""\
#!/bin/bash
set -e
cd "${{0%/*}}" || exit
. ${{WM_PROJECT_DIR:?}}/bin/tools/RunFunctions
{MONITOR_CLEANUP}

{STOPAT_RESTORE}
{surface_block}
runApplication surfaceFeatureExtract
runApplication blockMesh
runApplication snappyHexMesh -overwrite -noFunctionObjects
if [ -f system/snappyHexMeshDict_layering ]; then
    runApplication -s layering snappyHexMesh -overwrite -noFunctionObjects -dict system/snappyHexMeshDict_layering
fi
runApplication checkMesh -allGeometry -allTopology -noFunctionObjects
{PRESERVE_LAYER_FIELDS}{invalid_cell_guard}
{allrun_split_ground}runApplication renumberMesh -overwrite -noFunctionObjects
# potentialFoam only initialises the flow field; a failure is non-fatal but is
# surfaced so a poor start field is not later mistaken for a solver problem.
if ! runApplication potentialFoam -noFunctionObjects; then
    echo "WARNING: potentialFoam failed (see log.potentialFoam) — continuing with the default initial field." >&2
fi

# Start convergence monitor in background
python3 ./convergence_monitor.py > log.convergenceMonitor 2>&1 &
MONITOR_PID=$!

SOLVER_STATUS=0
runApplication simpleFoam || SOLVER_STATUS=$?

stop_monitor

{divergence_check_block}[ "$SOLVER_STATUS" -ne 0 ] || echo "Done."
exit "$SOLVER_STATUS"
""")

    # ---- Allclean ----
    _write_script(case_dir / "Allclean", """\
#!/bin/bash
cd "${0%/*}" || exit
. ${WM_PROJECT_DIR:?}/bin/tools/CleanFunctions

cleanCase
rm -rf constant/polyMesh constant/extendedFeatureEdgeMesh
rm -f constant/triSurface/*.eMesh
rm -f log.*
rm -f monitor_status.json monitor_status.json.tmp
rm -rf postProcessing
rm -rf meshDiagnostics
# Restore stopAt in controlDict if it was changed by convergence monitor
if [ -f system/controlDict ]; then
    sed -i 's/stopAt.*writeNow/stopAt          endTime/' system/controlDict
fi
[ -d 0.orig ] && rm -rf 0 && cp -r 0.orig 0
""")

    # ---- run.sh (SLURM) - Full improved version ----
    load_lines = []
    if openfoam_module:
        if isinstance(openfoam_module, list):
            for mod in openfoam_module:
                load_lines.append(f"module load {mod}")
        else:
            load_lines.append(f"module load {openfoam_module}")
    if openfoam_source:
        load_lines.append(f"source {openfoam_source}")

    openfoam_load = "\n".join(load_lines) if load_lines else ""

    dir_setup_and_cleanup = """\
ORIG_DIR=$PWD
SOLVER_PHASE=0
RECONSTRUCTION_ATTEMPTED=0
PRESERVE_PROCESSORS=0
cd "$ORIG_DIR"

# Ensure interrupted parallel runs attempt reconstruction
cleanup() {
    STATUS=$?
    trap - EXIT
    stop_monitor
    echo ">>> Job exiting..."
    if [ "$SOLVER_PHASE" -eq 1 ] && [ "$RECONSTRUCTION_ATTEMPTED" -eq 0 ] && ls -d processor* > /dev/null 2>&1; then
        echo ">>> Interrupted! Attempting to reconstruct latest time..."
        if reconstructPar -latestTime > log.reconstructPar_cleanup 2>&1; then
            rm -rf processor*
        else
            echo ">>> Reconstruction failed; preserving processor results." >&2
            [ "$STATUS" -ne 0 ] || STATUS=1
        fi
    fi
    echo "=============================================="
    echo "Job finished at $(date)"
    echo "=============================================="
    exit "$STATUS"
}
trap cleanup EXIT"""

    exclude_val = hostlist_value(slurm.get("exclude"))
    nodelist_val = hostlist_value(slurm.get("nodelist"))
    exclude_line = f"#SBATCH --exclude={exclude_val}\n" if exclude_val else ""
    nodelist_line = f"#SBATCH --nodelist={nodelist_val}\n" if nodelist_val else ""
    if slurm.get("exclusive") is True:
        nodelist_line += "#SBATCH --exclusive\n"

    _write_script(case_dir / "run.sh", f"""\
#!/bin/bash
#SBATCH --job-name={case_name}
#SBATCH --qos={qos}
#SBATCH --partition={partition}
{exclude_line}{nodelist_line}#SBATCH --nodes={nodes}
#SBATCH --ntasks={n}
#SBATCH --cpus-per-task={cpus_per_task}
#SBATCH --mem-per-cpu={mem_per_cpu}
#SBATCH --time={time_limit}
#SBATCH --output={case_name}_%j.log

echo "=============================================="
echo "Job ID   : $SLURM_JOB_ID"
echo "Node     : $(hostname)"
echo "Cores    : $SLURM_NTASKS"
echo "QoS      : {qos}"
echo "Started  : $(date)"
echo "=============================================="

# Stage clock (epoch seconds) for the budget wall time: job start to the end of the
# solver, so queue wait, reconstruction and post-processing are not counted.
rm -f log.timing
mark() {{ echo "$1 $(date +%s)" >> log.timing; }}
mark job_start

# Load environment
module purge
{openfoam_load}

# Extra safety (if a module defines FOAM_INST_DIR but doesn't source bashrc)
if [ -n "${{FOAM_INST_DIR:-}}" ]; then
    source ${{FOAM_INST_DIR}}/etc/bashrc 2>/dev/null || true
fi

# Configure Open MPI to use node-local storage (/dev/shm or /tmp) for shared memory
# backing files, preventing extreme lock contention and latency on network scratch (NFS/Lustre)
if [ -d "/dev/shm" ] && [ -w "/dev/shm" ]; then
    export OMPI_MCA_orte_tmpdir_base="/dev/shm"
    export OMPI_MCA_pmix_server_tmpdir="/dev/shm"
elif [ -d "/tmp" ] && [ -w "/tmp" ]; then
    export OMPI_MCA_orte_tmpdir_base="/tmp"
    export OMPI_MCA_pmix_server_tmpdir="/tmp"
fi
export OMPI_MCA_shmem_mmap_enable_nfs_warning=0

set -e
{MONITOR_CLEANUP}

{dir_setup_and_cleanup}

# Restore stopAt (in case previous run was stopped by monitor)
if [ -f system/controlDict ]; then
    sed -i 's/stopAt.*writeNow/stopAt          endTime/' system/controlDict
fi
{surface_block}
# ======================== MESH ========================
mark mesh_start
echo ">>> Running surfaceFeatureExtract"
surfaceFeatureExtract > log.surfaceFeatureExtract 2>&1

echo ">>> Running blockMesh"
blockMesh > log.blockMesh 2>&1

echo ">>> Decomposing for meshing"
decomposePar > log.decomposePar 2>&1

echo ">>> Running snappyHexMesh (parallel)"
mpirun -np $SLURM_NTASKS snappyHexMesh -overwrite -noFunctionObjects -parallel > log.snappyHexMesh 2>&1

if [ -f system/snappyHexMeshDict_layering ]; then
    echo ">>> Running snappyHexMesh layering pass (quality gate relaxed)"
    mpirun -np $SLURM_NTASKS snappyHexMesh -overwrite -noFunctionObjects -parallel -dict system/snappyHexMeshDict_layering > log.snappyHexMesh.layering 2>&1
fi

echo ">>> Checking mesh (parallel)"
mpirun -np $SLURM_NTASKS checkMesh -allGeometry -allTopology -noFunctionObjects -parallel > log.checkMesh 2>&1

{PRESERVE_LAYER_FIELDS}{invalid_cell_guard}

echo ">>> Reconstructing mesh"
reconstructParMesh -constant > log.reconstructParMesh 2>&1
rm -rf processor*
{slurm_split_ground}
echo ">>> Renumbering mesh"
renumberMesh -overwrite -noFunctionObjects > log.renumberMesh 2>&1
mark mesh_end

# ======================== SOLVE ========================
SOLVER_PHASE=1
echo ">>> Decomposing for solver"
decomposePar > log.decomposePar.solver 2>&1

echo ">>> Running potentialFoam"
# potentialFoam only initialises the flow field; a failure is non-fatal but is
# surfaced so a poor start field is not later mistaken for a solver problem.
if ! mpirun -np $SLURM_NTASKS potentialFoam -noFunctionObjects -parallel > log.potentialFoam 2>&1; then
    echo ">>> WARNING: potentialFoam failed (see log.potentialFoam) — continuing with the default initial field." >&2
fi

echo ">>> Starting convergence monitor"
python3 ./convergence_monitor.py > log.convergenceMonitor 2>&1 &
MONITOR_PID=$!

echo ">>> Running simpleFoam"
SOLVER_STATUS=0
mark solver_start
mpirun -np $SLURM_NTASKS simpleFoam -parallel > log.simpleFoam 2>&1 || SOLVER_STATUS=$?
mark solver_end

# Stop monitor
stop_monitor

{divergence_check_block}{slurm_reconstruct}
exit "$SOLVER_STATUS"
""")
