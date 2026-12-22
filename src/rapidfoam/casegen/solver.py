"""Solver-related OpenFOAM dict writers.

Generates: controlDict, fvSchemes, fvSolution, decomposeParDict

Single-stage pipeline: robust bounded schemes with tight p relTol
and conservative relaxation. No scheme switching needed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from rapidfoam.core.axes import flow_axis_index_sign, parse_axis, up_axis_index
from rapidfoam.core.foam import FOOTER, bool_str, foam_header
from rapidfoam.core.wheels import force_patches as wheel_force_patches

# ============================================================
# CONTROLDICT
# ============================================================

def write_control_dict(cfg: dict[str, Any], case_dir: Path) -> None:
    """Generate controlDict with force function objects."""
    stl_names = cfg["stl_names"]
    # Total force objects: every STL part, minus the wheels when wheels.include_in_forces
    # is false (a balance that does not measure independently supported wheels).
    force_patches = " ".join(wheel_force_patches(cfg, stl_names))
    # Wall shear stress is a flow field, not a balance reading: always every part.
    shear_patches = " ".join(stl_names)
    solver = cfg["solver"]

    drag_vec = parse_axis(cfg["outputs"]["drag_axis"])
    df_vec = parse_axis(cfg["outputs"]["downforce_axis"])
    drag_dir = f"({drag_vec[0]} {drag_vec[1]} {drag_vec[2]})"
    lift_dir = f"({df_vec[0]} {df_vec[1]} {df_vec[2]})"

    # Pitch axis = liftDir x dragDir. For the default FSAE convention
    # (drag=-Z, downforce=-Y) this gives +X, matching the standard
    # right-handed pitch axis (nose-up positive).
    pitch = (
        df_vec[1] * drag_vec[2] - df_vec[2] * drag_vec[1],
        df_vec[2] * drag_vec[0] - df_vec[0] * drag_vec[2],
        df_vec[0] * drag_vec[1] - df_vec[1] * drag_vec[0],
    )
    pitch_dir = f"({pitch[0]} {pitch[1]} {pitch[2]})"

    refs = cfg["force_refs"]
    cofr = refs["CofR"]
    cofr_str = f"({cofr[0]} {cofr[1]} {cofr[2]})"
    rho = cfg["fluid"]["rho"]
    velocity = cfg["flow"]["velocity"]

    # Optional diagnostic outputs so the spatial load map can be inspected in
    # ParaView and the extrema located by telemetry. Defaults on; set
    # ``field_outputs.<name>: false`` to suppress.
    field_outputs = cfg.get("field_outputs")
    if not isinstance(field_outputs, dict):
        field_outputs = {}
    y_plus_field = bool(field_outputs.get("y_plus", True))
    y_plus_write = "        writeFields     true;\n" if y_plus_field else ""
    wall_fields = ""
    if bool(field_outputs.get("wall_shear_stress", True)):
        wall_fields += (
            "\n    wallShearStress\n    {\n"
            "        type            wallShearStress;\n"
            "        libs            (fieldFunctionObjects);\n"
            "        writeControl    writeTime;\n"
            f"        patches         ({shear_patches});\n"
            "    }\n"
        )
    # Locate the extrema of a volume field: gives the max y+ AND its coordinate,
    # which is the useful form of the near-wall tail (small text reduction).
    if bool(field_outputs.get("field_min_max", True)):
        wall_fields += (
            "\n    fieldMinMax\n    {\n"
            "        type            fieldMinMax;\n"
            "        libs            (fieldFunctionObjects);\n"
            "        writeControl    writeTime;\n"
            "        fields          (yPlus k omega);\n"
            "        mode            component;\n"
            "        writeLocation   true;\n"
            "    }\n"
        )
    # Opt-in: the y+ of every model wall face, with the face geometry, as legacy
    # ASCII VTK (postProcessing/yPlusSurfaces/<time>/), so post-processing can
    # compute the area-weighted y+ distribution (postproc.yplus). Placed after the
    # yPlus object, which computes the field it samples.
    if bool(field_outputs.get("y_plus_distribution", False)):
        surfaces = ""
        for part in stl_names:
            surfaces += (
                f"            yplus_{part}\n            {{\n"
                "                type        patch;\n"
                f"                patches     ({part});\n"
                "                interpolate false;\n"
                "            }\n"
            )
        wall_fields += (
            "\n    yPlusSurfaces\n    {\n"
            "        type            surfaces;\n"
            "        libs            (sampling);\n"
            "        writeControl    writeTime;\n"
            "        surfaceFormat   vtk;\n"
            "        formatOptions   { vtk { format ascii; legacy true; } }\n"
            "        fields          (yPlus);\n"
            "        interpolationScheme cell;\n"
            "        surfaces\n        {\n"
            f"{surfaces}"
            "        }\n"
            "    }\n"
        )
    # Opt-in volume field for wake/vortex visualization in ParaView.
    if bool(field_outputs.get("vorticity", False)):
        wall_fields += (
            "\n    vorticity\n    {\n"
            "        type            vorticity;\n"
            "        libs            (fieldFunctionObjects);\n"
            "        writeControl    writeTime;\n"
            "    }\n"
        )

    inlet_probe = cfg.get("inlet_probe")
    probe_block = ""
    if isinstance(inlet_probe, dict) and isinstance(inlet_probe.get("location"), list):
        px, py, pz = [float(v) for v in inlet_probe["location"][:3]]
        probe_block = (
            "\n    inletProbe\n    {\n"
            "        type            probes;\n"
            "        libs            (sampling);\n"
            "        writeControl    writeTime;\n"
            "        fields          (k omega);\n"
            f"        probeLocations  (({px:.8g} {py:.8g} {pz:.8g}));\n"
            "    }\n"
        )

    # Per-patch forces for multi-part geometry
    per_patch = ""
    if len(stl_names) > 1:
        for p in stl_names:
            per_patch += f"""
    forces_{p}
    {{
        type            forces;
        libs            (forces);
        writeControl    timeStep;
        writeInterval   1;
        patches         ({p});
        rho             rhoInf;
        rhoInf          {rho};
        CofR            {cofr_str};
    }}
"""

    content = f"""\
application     simpleFoam;

startFrom       latestTime;
stopAt          endTime;
endTime         {solver["end_time"]};
deltaT          1;

writeControl    timeStep;
writeInterval   {solver["write_interval"]};
purgeWrite      {solver["purge_write"]};
writeFormat     binary;
writePrecision  8;
writeCompression off;
timeFormat      general;
timePrecision   6;
runTimeModifiable true;
writeAtEnd      true;

functions
{{
    forces
    {{
        type            forces;
        libs            (forces);
        writeControl    timeStep;
        writeInterval   1;
        patches         ({force_patches});
        rho             rhoInf;
        rhoInf          {rho};
        CofR            {cofr_str};
    }}

    forceCoeffs
    {{
        type            forceCoeffs;
        libs            (forces);
        writeControl    timeStep;
        writeInterval   1;
        patches         ({force_patches});
        rho             rhoInf;
        rhoInf          {rho};
        CofR            {cofr_str};
        liftDir         {lift_dir};
        dragDir         {drag_dir};
        pitchAxis       {pitch_dir};
        magUInf         {velocity};
        lRef            {refs["lRef"]};
        Aref            {refs["Aref"]};
    }}
{per_patch}
    residuals
    {{
        type            solverInfo;
        libs            (utilityFunctionObjects);
        writeControl    timeStep;
        writeInterval   1;
        fields          (U p k omega);
    }}

    yPlus
    {{
        type            yPlus;
        libs            (fieldFunctionObjects);
        writeControl    writeTime;
{y_plus_write}    }}
{probe_block}{wall_fields}}}

"""
    (case_dir / "system" / "controlDict").write_text(
        foam_header("controlDict") + content + FOOTER
    )


# ============================================================
# FVSCHEMES
# ============================================================

def write_fv_schemes(cfg: dict[str, Any], case_dir: Path) -> None:
    """Generate fvSchemes — bounded TVD/upwind schemes, cell-limited."""
    s = cfg["schemes"]

    content = f"""\
ddtSchemes      {{ default steadyState; }}

gradSchemes
{{
    default         Gauss linear;
    grad(U)         {s.get("grad_U", s["grad"])};
    grad(k)         {s.get("grad_k", s["grad"])};
    grad(omega)     {s.get("grad_omega", s["grad"])};
}}

divSchemes
{{
    default         none;
    div(phi,U)      {s["div_U"]};
    div(phi,k)      {s["div_k"]};
    div(phi,omega)  {s["div_omega"]};
    div((nuEff*dev2(T(grad(U))))) Gauss linear;
}}

laplacianSchemes {{ default {s["laplacian"]}; }}
interpolationSchemes {{ default linear; }}
snGradSchemes    {{ default {s["snGrad"]}; }}
wallDist         {{ method {s["wallDist"]}; }}

"""
    (case_dir / "system" / "fvSchemes").write_text(
        foam_header("fvSchemes") + content + FOOTER
    )


# ============================================================
# FVSOLUTION
# ============================================================

def write_fv_solution(cfg: dict[str, Any], case_dir: Path) -> None:
    """Generate fvSolution — tight p relTol, conservative relaxation."""
    solvers = cfg["linear_solvers"]
    simple = cfg["simple"]
    relax = cfg["relaxation"]
    pot = cfg["potential_flow"]

    p = solvers["p"]
    u = solvers["U"]
    eq_relax = relax["equations"]
    field_relax = relax["fields"]

    eq_str = " ".join(f"{k} {v};" for k, v in eq_relax.items())
    field_str = " ".join(f"{k} {v};" for k, v in field_relax.items())

    content = f"""\
solvers
{{
    p
    {{
        solver          {p["solver"]};
        smoother        {p["smoother"]};
        tolerance       {p["tolerance"]};
        relTol          {p["relTol"]};
        nPreSweeps      {p["nPreSweeps"]};
        nPostSweeps     {p["nPostSweeps"]};
        cacheAgglomeration {bool_str(p["cacheAgglomeration"])};
        agglomerator    {p["agglomerator"]};
        nCellsInCoarsestLevel {p["nCellsInCoarsestLevel"]};
        mergeLevels     {p["mergeLevels"]};
    }}

    Phi
    {{
        $p;
    }}

    "(U|k|omega)"
    {{
        solver          {u["solver"]};
        preconditioner  {u["preconditioner"]};
        tolerance       {u["tolerance"]};
        relTol          {u["relTol"]};
        minIter         {u["minIter"]};
    }}
}}

SIMPLE
{{
    nNonOrthogonalCorrectors {simple["nNonOrthogonalCorrectors"]};
    consistent      {bool_str(simple["consistent"])};
}}

potentialFlow
{{
    nNonOrthogonalCorrectors {pot["nNonOrthogonalCorrectors"]};
}}

relaxationFactors
{{
    equations {{ {eq_str} }}
    fields    {{ {field_str} }}
}}

"""
    (case_dir / "system" / "fvSolution").write_text(
        foam_header("fvSolution") + content + FOOTER
    )


# ============================================================
# DECOMPOSEPARDICT
# ============================================================

def _domain_divisions(n_procs: int) -> tuple[int, int, int]:
    """Three factors of *n_procs* as close to each other as possible, largest first."""
    options = [
        (n_procs // (b * c), b, c)
        for c in range(1, n_procs + 1) if n_procs % c == 0
        for b in range(c, n_procs // c + 1) if (n_procs // c) % b == 0 and n_procs // (b * c) >= b
    ]
    return min(options, key=lambda f: (f[0] - f[2], f[0]))


def write_decompose_par_dict(cfg: dict[str, Any], case_dir: Path) -> None:
    """Generate decomposeParDict."""
    parallel = cfg["parallel"]
    content = (
        f"numberOfSubdomains  {parallel['n_procs']};\n\n"
        f"method          {parallel['method']};\n\n"
    )
    if parallel["method"] in ("hierarchical", "simple"):
        # Geometric methods need the divisions per axis: most along the flow, fewest vertically.
        flow_idx, up_idx = flow_axis_index_sign(cfg)[0], up_axis_index(cfg)
        divisions = [0, 0, 0]
        for axis, count in zip((flow_idx, 3 - flow_idx - up_idx, up_idx), _domain_divisions(parallel["n_procs"])):
            divisions[axis] = count
        n_text = " ".join(str(count) for count in divisions)
        content += f"{parallel['method']}Coeffs\n{{\n    n           ({n_text});\n}}\n\n"
    (case_dir / "system" / "decomposeParDict").write_text(
        foam_header("decomposeParDict") + content + FOOTER
    )
