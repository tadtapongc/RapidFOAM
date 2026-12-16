# Global layer settings screen: do the endplate fixes help on any geometry?

**Status: plan written 2026-12-13; built and submitted the same day (see *Build log* and *Run
log*).** The rule below is fixed
before any case is generated. Any later change is written here, with its reason, before the
affected cases are generated.

## Question

Two global snappyHexMesh layer settings passed the endplate screen
([endplate_layers.md](endplate_layers.md), Stage B, Tyrrell h/c 0.112, wall-resolved):

| Setting | Default | Candidate | Endplate in-band gain | Wing in-band |
| :--- | ---: | ---: | ---: | ---: |
| `minMedialAxisAngle` (`medial_angle`) | 90 | 130 | +15.9 points | −0.4 |
| `nSmoothThickness` (`smooth_thickness`) | 20 | 5 | +11.8 points | +0.8 |

Both change every part of every case. Does either, or both together, give more parts their
prism layers across different geometries, without costing any part its layers?

The per-part fixes (`endplate_level`, `endplate_stack`) are not in this screen. They need someone
to know which part is thin, so they cannot be defaults. An automatic "refine thin parts" rule
would be a separate study.

## Why these benchmarks

| Benchmark | Config | Parts | Why |
| :--- | :--- | :--- | :--- |
| `ahmed_25deg` | `fast` preset | body, stilts | a bluff body; the stilts lose layers |
| `tyrrell026_ground_h0112` | `fast` preset | wing, endplate | the geometry the settings were found on, at the shipped preset |
| `tyrrell026_freestream` | `fast` preset | wing, endplate | the same wing, with no ground |
| `drivaer_notchback` | `fast` preset | body, wheels, plinths | a car: the target use; its `fast` stack is only 29 % complete |
| `zerihan_double_datum_h0158` | `fast` preset | wing, flap, endplate | a slot of 7.6–8.6 mm between wing and flap |
| `tyrrell026_freestream` | own config (wall-resolved) | wing, endplate | the 3.7 mm stack away from the ground |
| `zerihan_double_datum_h0158` | own config (wall-resolved) | wing, flap, endplate | **the guard case** |

**Why Zerihan is the guard case.** In the slot, two full 3.7 mm stacks would nearly fill the gap.
snappy's medial-axis rule deliberately thins them to about 1.1–1.3 mm
([../../README.md](../../../README.md), wall-resolved settings). `minMedialAxisAngle` 130 weakens
that rule, so a harm on the flap would show here first.

**Configs.** The `fast` preset is the shipped `c09`, which is what the team runs. The `standard`
preset was being rebuilt by `search_standard_r1` (stopped 2026-12-14; the rebuild now follows
[`preset_from_zero.md`](../../notes/preset_from_zero.md)), so it is not screened now; see *After the
screen*. Tyrrell h/c 0.112 in its own wall-resolved config is already measured in Stage B, so it
is not re-run.

## Method

- **One study file per benchmark and config**, `kind: "mesh"` with `"wall_cells": true`, as for
  the endplate screen.
- **Four variants each:** `control`, `medial_angle`, `smooth_thickness`, and `both` (the two
  changes together).
- **Preset cases** use the overrides `search_fast_r2` used to judge `c09`. Those remove each
  benchmark's own mesh settings, `mesh_regions` included, and run DrivAer as a half car.
  **Wall-resolved cases** keep the benchmark's own config, as in Stage B. *(Changed while
  building; see the Build log.)*
- **One commit for all cases.** Every candidate's dictionaries are diffed against its control's
  before submission; only the changed setting may differ.
- **Measure:** the in-band share of each part from `wall_cells.py`: the first wall cell within
  1.5 × the target either way. The ground is not a part. The `fast` preset has no ground layers.

## Rule (draft, to be fixed before any case is generated)

**Per pair (one candidate against its control).** A candidate passes if all of these hold:

1. it meshes, its checkMesh log is complete, it has no new kind of fatal mesh issue, and the
   refinement cap is not reached;
2. its mesh verdict is no worse than the control's;
3. its cells are at most 1.25 × the control's;
4. **every part's** in-band share is no more than 2 points below the control's (the guard is per
   part, so a small part such as the stilts or the wheels cannot hide behind a large one);
5. at least one gain:
   - the parts' area-weighted in-band share is at least 5 points above the control's, **or**
   - any single part's in-band share is at least 10 points above the control's.

**Across pairs.** There are 7 pairs per candidate, and a pair "has room" if any part of its control
is below 90 % in-band. A candidate goes on only if:
- it does no harm on any of the 7 pairs (checks 1–4), **and**
- it passes on at least half of the pairs with room, rounded up.

Missing values count as a fail.

Reported alongside, not scored:
- in-band and near-target share per part;
- snappy's average layers per part;
- face-tet errors, max skewness and non-orthogonality;
- mesh core-hours.

## Needed before running

Small additions to the focused mesh screen (`sensitivity.py`), with tests:

- **`"parts"` as a patch list.** `focus_patches` / `guard_patches` can say `"parts"`, meaning
  every STL part in the case's `case_config.json`. DrivAer and Zerihan then need no hand-written
  patch lists.
- **A per-part guard.** `guard_each_patch: true` applies `guard_in_band_drop_pts` to each guarded
  patch on its own. Today it applies to their area-weighted mean.
- **The "any single part" gain arm.** `focus_any_patch_gain_pts`.

## Cost

28 mesh-only jobs (7 pairs × 4 variants):

- **Preset cases** (20 jobs): the earlier `fast` screens were 0.3–2.4 M cells. All but DrivAer take
  minutes; DrivAer `fast` runs on 32 cores.
- **Wall-resolved cases** (8 jobs): about 25–40 minutes each on 16 cores, as in Stage B. That is
  about 5–10 core-hours each.

The study's queue footprint is up to 4 × 32 + 24 × 16 = 512 cores, against the 192-core limit,
so the jobs will run in waves.

## After the screen

- **A candidate that clears the screen** goes into the rebuild of the `standard` preset as a fixed
  setting: the next `search_standard` round, or a confirmation run against the shipped `fast`
  (`c09`). *(2026-12-14: the preset rebuild now follows `preset_from_zero.md`, which does not take
  settings from earlier studies, so a passing candidate would only feed a confirmation against `c09`.)* It is then judged on forces against the wind tunnel, the way the presets are judged.
  The full-solve rule is written before those runs.
- **If neither clears it:** both settings stay at their defaults. The endplate fix stays a per-case
  choice, as `mesh_regions.endplate`, and the "refine thin parts" rule becomes the next question.
- **Either way, the Tyrrell Stage C solve (`endplate_level`) is separate.** It asks whether fixing
  the endplate moves C_L.

## Build log

- **Built 2026-12-13.**
  - **Code:** `sensitivity.py` gained `"parts"` patch lists, `guard_each_patch` and
    `focus_any_patch_gain_pts`, with tests in `tests/test_endplate_layers.py`.
  - **Study files:** seven, `../global_*.json`, written from one script, so the rule text and
    thresholds are identical. The rule above is the `decision` of each.
- **Changed from the draft: preset overrides.** The draft used the `presets_<benchmark>/fast`
  bases. Those predate the preset rebuild: they keep `mesh_regions` and run DrivAer as a full car.
  `c09` was judged by `search_fast_r2`, which removes the benchmark mesh settings, `mesh_regions`
  included, and runs DrivAer as a half car. The preset studies copy those overrides, so this screen
  tests what `c09` actually produces.
- **Changed from the draft: resources** (no change to any mesh setting; control and candidates are
  identical):
  - the wall-resolved Zerihan mesh was 18.9 M cells when recorded, so its jobs get 32 cores,
    4 GB per core and 8 h;
  - wall-resolved Tyrrell free air (8.4 M) gets 16 cores, 3 GB per core and 3 h;
  - preset cases get 16 cores (DrivAer 32), 2 GB per core and 3 h.
- **Generated locally: 24 cases** (all but DrivAer). Every candidate's
  `snappyHexMeshDict`, `snappyHexMeshDict_layering`, `blockMeshDict`, `controlDict`,
  `decomposeParDict` and `wall_cell_targets.json` differ from its control's only in the changed
  setting or settings.
- **What the `fast` controls request:** 8 layers at expansion 1.15, surface level (3 4), with
  first layers of 0.58 mm (Ahmed), 0.99 mm (Tyrrell) and 0.70 mm (Zerihan). A 0.70 mm first layer
  gives a stack of about 9.6 mm, more than Zerihan's 7.6–8.6 mm slot, so the medial-axis rule is
  certainly active there.
- **DrivAer** is generated on the cluster, where its STLs are; they are not stored in git. That
  needs this tooling committed and the cluster checkout updated first.

## Run log

- **24 jobs submitted 2026-12-13, all but DrivAer.** The cases were generated locally from the
  tree committed as `9af849c` and copied to the cluster. The cluster checkout was fast-forwarded to
  `9af849c` first. Each study's jobs, in the order `both`, `control`, `medial_angle`,
  `smooth_thickness`:

  | Study | Jobs |
  | :--- | :--- |
  | `global_ahmed_25deg_fast` | 338681–338684 |
  | `global_tyrrell026_freestream_fast` | 338685–338688 |
  | `global_tyrrell026_freestream_wr` | 338689–338692 |
  | `global_tyrrell026_h0112_fast` | 338693–338696 |
  | `global_zerihan_h0158_fast` | 338697–338700 |
  | `global_zerihan_h0158_wr` | 338701–338704 |
- **DrivAer, 4 jobs submitted 2026-12-13.** Generated on the cluster at `9af849c`, half car
  (`-y` symmetry at y = 0), 32 cores; first layer at the y⁺ 30 target, not clamped. Each
  candidate's layer settings differ from the control's only in the changed setting or settings.

  | Study | Jobs |
  | :--- | :--- |
  | `global_drivaer_notchback_fast` | 338711–338714 |
- **2026-12-14 08:31:** 26 of 28 jobs done; DrivAer 338713 and 338714 still pending. Results not yet
  evaluated against the rule.
