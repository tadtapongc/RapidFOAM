"""Split-floor ``topoSetDict`` and ``createPatchDict`` writers.

When ``flow.ground_no_slip_start`` is configured, ground boundary faces upstream
of that flow-axis coordinate are selected via ``topoSet`` (``patchToFace`` on the
ground patch intersected with ``boxToFace``) and moved by ``createPatch`` into a
slip ``patch`` (``<ground>_upstream``). Nothing is written when the option is
unset, keeping default case output byte-identical.
"""

from __future__ import annotations

from pathlib import Path

from rapidfoam.core.foam import FOOTER, foam_header
from rapidfoam.meshing.context import MeshContext
from rapidfoam.meshing.plan import MeshPlan


def write_split_ground_dicts(plan: MeshPlan, ctx: MeshContext, case_dir: Path) -> None:
    """Write ``system/topoSetDict`` and ``system/createPatchDict`` when split floor is active."""
    split_start = ctx.ground_no_slip_start
    upstream_patch = ctx.ground_upstream_patch
    if split_start is None or not upstream_patch:
        return

    ground_patch = ctx.patches["ground"]
    if ground_patch not in set(ctx.faces.values()):
        return

    box = plan.domain_box
    bmin = [float(v) for v in box["min"]]
    bmax = [float(v) for v in box["max"]]
    pad = [max(1.0, 0.1 * (bmax[i] - bmin[i])) for i in range(3)]

    sel_min = [bmin[i] - pad[i] for i in range(3)]
    sel_max = [bmax[i] + pad[i] for i in range(3)]
    fi = ctx.flow_index
    if ctx.flow_sign > 0:
        sel_max[fi] = float(split_start)
    else:
        sel_min[fi] = float(split_start)

    face_set = f"{upstream_patch}_faces"
    pmin = f"({sel_min[0]:g} {sel_min[1]:g} {sel_min[2]:g})"
    pmax = f"({sel_max[0]:g} {sel_max[1]:g} {sel_max[2]:g})"

    topo_content = f"""\
actions
(
    {{
        name    {face_set};
        type    faceSet;
        action  new;
        source  patchToFace;
        patch   {ground_patch};
    }}
    {{
        name    {face_set};
        type    faceSet;
        action  subset;
        source  boxToFace;
        box     {pmin} {pmax};
    }}
);

"""
    create_patch_content = f"""\
pointSync false;

patches
(
    {{
        name {upstream_patch};
        patchInfo
        {{
            type patch;
        }}
        constructFrom set;
        set {face_set};
    }}
);

"""
    sys_dir = case_dir / "system"
    sys_dir.mkdir(parents=True, exist_ok=True)
    (sys_dir / "topoSetDict").write_text(
        foam_header("topoSetDict") + topo_content + FOOTER,
        encoding="utf-8",
    )
    (sys_dir / "createPatchDict").write_text(
        foam_header("createPatchDict") + create_patch_content + FOOTER,
        encoding="utf-8",
    )


__all__ = ["write_split_ground_dicts"]
