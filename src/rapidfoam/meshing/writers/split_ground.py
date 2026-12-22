"""Split-floor ``topoSetDict`` and ``createPatchDict`` writers.

Two optional splits of the ground patch, both done after meshing with ``topoSet``
(``patchToFace`` on the ground patch intersected with ``boxToFace``) and
``createPatch``:

* ``flow.ground_no_slip_start`` - ground faces upstream of that flow-axis coordinate
  move into a slip ``patch`` (``<ground>_upstream``);
* ``flow.belt`` - ground faces inside the belt box move into ``<ground>_belt``, which
  moves at the free-stream speed while the rest of the floor keeps the ground mode
  (a partial-width rolling road).

Nothing is written when neither is set, keeping default case output byte-identical.
"""

from __future__ import annotations

from pathlib import Path

from rapidfoam.core.foam import FOOTER, foam_header
from rapidfoam.meshing.context import MeshContext
from rapidfoam.meshing.plan import MeshPlan


def _vec(v: list[float]) -> str:
    return f"({v[0]:g} {v[1]:g} {v[2]:g})"


def _select_actions(face_set: str, ground_patch: str, sel_min: list[float], sel_max: list[float]) -> str:
    return f"""\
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
        box     {_vec(sel_min)} {_vec(sel_max)};
    }}
"""


def _patch_entry(patch: str, face_set: str, patch_type: str = "patch") -> str:
    return f"""\
    {{
        name {patch};
        patchInfo
        {{
            type {patch_type};
        }}
        constructFrom set;
        set {face_set};
    }}
"""


def write_split_ground_dicts(plan: MeshPlan, ctx: MeshContext, case_dir: Path) -> None:
    """Write ``system/topoSetDict`` and ``system/createPatchDict`` when a ground split is active."""
    ground_patch = ctx.patches["ground"]
    if ground_patch not in set(ctx.faces.values()):
        return

    box = plan.domain_box
    bmin = [float(v) for v in box["min"]]
    bmax = [float(v) for v in box["max"]]
    pad = [max(1.0, 0.1 * (bmax[i] - bmin[i])) for i in range(3)]

    actions: list[str] = []
    entries: list[str] = []

    split_start = ctx.ground_no_slip_start
    upstream_patch = ctx.ground_upstream_patch
    if split_start is not None and upstream_patch:
        sel_min = [bmin[i] - pad[i] for i in range(3)]
        sel_max = [bmax[i] + pad[i] for i in range(3)]
        fi = ctx.flow_index
        if ctx.flow_sign > 0:
            sel_max[fi] = float(split_start)
        else:
            sel_min[fi] = float(split_start)
        face_set = f"{upstream_patch}_faces"
        actions.append(_select_actions(face_set, ground_patch, sel_min, sel_max))
        entries.append(_patch_entry(upstream_patch, face_set))

    belt_box = ctx.ground_belt_box
    belt_patch = ctx.ground_belt_patch
    if belt_box is not None and belt_patch:
        ui = ctx.up_index
        sel_min = [float(v) for v in belt_box["min"]]
        sel_max = [float(v) for v in belt_box["max"]]
        # The belt is a region of the ground plane: span the whole domain height.
        sel_min[ui] = bmin[ui] - pad[ui]
        sel_max[ui] = bmax[ui] + pad[ui]
        face_set = f"{belt_patch}_faces"
        actions.append(_select_actions(face_set, ground_patch, sel_min, sel_max))
        # A wall like the rest of the floor: the solver rejects wall functions on any other type.
        entries.append(_patch_entry(belt_patch, face_set, "wall"))

    if not actions:
        return

    topo_content = "actions\n(\n" + "".join(actions) + ");\n\n"
    create_patch_content = "pointSync false;\n\npatches\n(\n" + "".join(entries) + ");\n\n"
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


def has_ground_split(ctx: MeshContext) -> bool:
    """True when :func:`write_split_ground_dicts` writes the dictionaries for *ctx*."""
    if ctx.patches.get("ground") not in set(ctx.faces.values()):
        return False
    upstream = ctx.ground_no_slip_start is not None and bool(ctx.ground_upstream_patch)
    belt = ctx.ground_belt_box is not None and bool(ctx.ground_belt_patch)
    return upstream or belt


__all__ = ["has_ground_split", "write_split_ground_dicts"]
