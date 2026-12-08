"""Boundary condition field writers (0/ directory).

Generates: U, p, k, omega, nut
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from rapidfoam.core.axes import vec_str
from rapidfoam.core.faces import effective_ground_mode, face_assignments, ground_belt_patch, ground_upstream_patch
from rapidfoam.core.fields import turbulence_values, velocity_vector
from rapidfoam.core.foam import FOOTER, foam_header

# Characters that are special in OpenFOAM's (ECMAScript) regular expressions. Only these are
# escaped: ECMAScript rejects an escaped non-syntax character such as "\-", which Python's
# re.escape produces, so a patch name like "car-body" stopped decomposePar.
_FOAM_REGEX_SPECIAL = re.compile(r"([\\^$.|?*+()\[\]{}])")


def _foam_regex_escape(name: str) -> str:
    """Escape *name* for a literal match in an OpenFOAM regex patch key."""
    return _FOAM_REGEX_SPECIAL.sub(r"\\\1", name)


def _wing_regex(stl_names: list[str]) -> str:
    """Build regex matching all wing/body patch names."""
    if len(stl_names) == 1:
        return _foam_regex_escape(stl_names[0])
    return "(" + "|".join(_foam_regex_escape(n) for n in stl_names) + ")"


def _ground_field_bcs(
    mode: str,
    vel: str,
    wf: dict[str, str],
    kv: str,
    ov: str,
    nv: str,
) -> dict[str, str]:
    """Return ``U/p/k/omega/nut`` BC bodies for a ground patch of the given mode."""
    if mode == "moving":
        u_bc = f"fixedValue;\n        value           uniform {vel};"
    elif mode == "fixed":
        u_bc = "noSlip;"
    else:
        u_bc = "slip;"

    if mode in ("moving", "fixed"):
        k_bc = f"{wf['k']};\n        value           uniform {kv};"
        omega_bc = f"{wf['omega']};\n        value           uniform {ov};"
        nut_bc = f"{wf['nut']};\n        value           uniform 0;"
    else:
        k_bc = "zeroGradient;"
        omega_bc = "zeroGradient;"
        nut_bc = f"calculated;\n        value           uniform {nv};"

    return {
        "U": f"        type            {u_bc}",
        "p": "        type            zeroGradient;",
        "k": f"        type            {k_bc}",
        "omega": f"        type            {omega_bc}",
        "nut": f"        type            {nut_bc}",
    }


def _wheel_u_blocks(cfg: dict[str, Any]) -> str:
    """``rotatingWallVelocity`` blocks for the rotating wheels (``cfg['wheel_motion']``).

    A literal patch name takes precedence over the body regex in OpenFOAM's
    boundaryField lookup, so these override the body's ``noSlip`` for the wheels only.
    """
    out = ""
    for wheel in cfg.get("wheel_motion") or []:
        out += f"""    {wheel["patch"]}
    {{
        type            rotatingWallVelocity;
        origin          {vec_str(tuple(wheel["origin"]))};
        axis            {vec_str(tuple(wheel["axis"]))};
        omega           {wheel["omega"]:.8g};
        value           uniform (0 0 0);
    }}
"""
    return out


def write_fields(cfg: dict[str, Any], case_dir: Path) -> None:
    """Write all 0/ boundary condition files."""
    k_val, omega_val, nut_val = turbulence_values(cfg)
    vel = vec_str(velocity_vector(cfg))
    patches = cfg["patches"]
    stl_names = cfg["stl_names"]
    wing_re = _wing_regex(stl_names)
    ground_mode = effective_ground_mode(cfg)

    wf = cfg["wall_functions"]
    nut_wf = wf["nut"]
    k_wf = wf["k"]
    omega_wf = wf["omega"]

    kv = f"{k_val:.6g}"
    ov = f"{omega_val:.6g}"
    nv = f"{nut_val:.6g}"

    ground_bcs = _ground_field_bcs(ground_mode, vel, wf, kv, ov, nv)
    slip_bcs = _ground_field_bcs("slip", vel, wf, kv, ov, nv)

    active_patches = set(face_assignments(cfg).values())
    has_ground = patches["ground"] in active_patches
    has_symmetry = patches["symmetry"] in active_patches
    upstream_patch = ground_upstream_patch(cfg) if has_ground else None
    belt_patch = ground_belt_patch(cfg) if has_ground else None
    moving_bcs = _ground_field_bcs("moving", vel, wf, kv, ov, nv)
    fixed_bcs = _ground_field_bcs("fixed", vel, wf, kv, ov, nv)
    plinths = [p for p in (cfg.get("contact_plinths") or []) if isinstance(p, dict) and p.get("patch")]

    def _opt_patch(condition: bool, name: str, body: str) -> str:
        if not condition:
            return ""
        return f"    {name}\n    {{\n{body}\n    }}\n"

    def _ground_blocks(field: str) -> str:
        out = _opt_patch(has_ground, patches["ground"], ground_bcs[field])
        if upstream_patch:
            out += _opt_patch(True, upstream_patch, slip_bcs[field])
        if belt_patch:
            out += _opt_patch(True, belt_patch, moving_bcs[field])
        for plinth in plinths:
            bcs = moving_bcs if plinth.get("mode") == "moving" else fixed_bcs
            out += _opt_patch(True, plinth["patch"], bcs[field])
        return out

    zero_dir = case_dir / "0"
    zero_dir.mkdir(parents=True, exist_ok=True)

    # ---- U ----
    u_ground = _ground_blocks("U")
    u_sym = _opt_patch(has_symmetry, patches["symmetry"], "        type            symmetry;")
    (zero_dir / "U").write_text(foam_header("U") + f"""\
dimensions      [0 1 -1 0 0 0 0];

internalField   uniform {vel};

boundaryField
{{
    {patches["inlet"]}
    {{
        type            fixedValue;
        value           uniform {vel};
    }}
    {patches["outlet"]}
    {{
        type            pressureInletOutletVelocity;
        value           uniform (0 0 0);
    }}
    "{wing_re}"
    {{
        type            noSlip;
    }}
{_wheel_u_blocks(cfg)}{u_ground}    {patches["walls"]}
    {{
        type            slip;
    }}
{u_sym}}}

""" + FOOTER)

    # ---- p ----
    p_ground = _ground_blocks("p")
    p_sym = _opt_patch(has_symmetry, patches["symmetry"], "        type            symmetry;")
    (zero_dir / "p").write_text(foam_header("p") + f"""\
dimensions      [0 2 -2 0 0 0 0];

internalField   uniform 0;

boundaryField
{{
    {patches["inlet"]}
    {{
        type            zeroGradient;
    }}
    {patches["outlet"]}
    {{
        type            fixedValue;
        value           uniform 0;
    }}
    "{wing_re}"
    {{
        type            zeroGradient;
    }}
{p_ground}    {patches["walls"]}
    {{
        type            zeroGradient;
    }}
{p_sym}}}

""" + FOOTER)

    # ---- k ----
    k_ground = _ground_blocks("k")
    k_sym = _opt_patch(has_symmetry, patches["symmetry"], "        type            symmetry;")
    (zero_dir / "k").write_text(foam_header("k") + f"""\
dimensions      [0 2 -2 0 0 0 0];

internalField   uniform {kv};

boundaryField
{{
    {patches["inlet"]}
    {{
        type            fixedValue;
        value           uniform {kv};
    }}
    {patches["outlet"]}
    {{
        type            inletOutlet;
        inletValue      uniform {kv};
        value           uniform {kv};
    }}
    "{wing_re}"
    {{
        type            {k_wf};
        value           uniform {kv};
    }}
{k_ground}    {patches["walls"]}
    {{
        type            zeroGradient;
    }}
{k_sym}}}

""" + FOOTER)

    # ---- omega ----
    om_ground = _ground_blocks("omega")
    om_sym = _opt_patch(has_symmetry, patches["symmetry"], "        type            symmetry;")
    (zero_dir / "omega").write_text(foam_header("omega") + f"""\
dimensions      [0 0 -1 0 0 0 0];

internalField   uniform {ov};

boundaryField
{{
    {patches["inlet"]}
    {{
        type            fixedValue;
        value           uniform {ov};
    }}
    {patches["outlet"]}
    {{
        type            inletOutlet;
        inletValue      uniform {ov};
        value           uniform {ov};
    }}
    "{wing_re}"
    {{
        type            {omega_wf};
        value           uniform {ov};
    }}
{om_ground}    {patches["walls"]}
    {{
        type            zeroGradient;
    }}
{om_sym}}}

""" + FOOTER)

    # ---- nut ----
    nut_ground = _ground_blocks("nut")
    nut_sym = _opt_patch(has_symmetry, patches["symmetry"], "        type            symmetry;")
    (zero_dir / "nut").write_text(foam_header("nut") + f"""\
dimensions      [0 2 -1 0 0 0 0];

internalField   uniform {nv};

boundaryField
{{
    {patches["inlet"]}
    {{
        type            calculated;
        value           uniform {nv};
    }}
    {patches["outlet"]}
    {{
        type            calculated;
        value           uniform {nv};
    }}
    "{wing_re}"
    {{
        type            {nut_wf};
        value           uniform 0;
    }}
{nut_ground}    {patches["walls"]}
    {{
        type            calculated;
        value           uniform {nv};
    }}
{nut_sym}}}

""" + FOOTER)

