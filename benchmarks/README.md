# RapidFOAM Validation Benchmarks

Canonical external-aerodynamics benchmarks comparing RapidFOAM (`snappyHexMesh` + `simpleFoam`, SIMPLEC, k-ω SST) against published experimental wind-tunnel datasets.

---

## Validation Overview

![RapidFOAM OpenFOAM v2606 Validation Summary](validation_summary.png)

## Available Benchmarks

| Benchmark | Category | Published Reference | Ref $C_d$ | Ref $C_l$ | Recorded (OpenFOAM v2606) | Evidence |
| :--- | :--- | :--- | :---: | :---: | :--- | :---: |
| `ahmed_0deg` | Bluff body | Ahmed et al. (1984), Fig. 4 | `0.250` *(±12%)* | — | **Re-run pending** — old run had the rear stilts 172 mm out of place (body `0.273`, not converged) | [old results](ahmed_0deg/results.json) |
| `ahmed_12_5deg` | Bluff body | Ahmed et al. (1984), Table 1 | `0.230` *(±12%)* | — | **Re-run pending** — old run had the rear stilts 172 mm out of place (body `0.259`, not converged) | [old results](ahmed_12_5deg/results.json) |
| `ahmed_25deg` | Bluff body | Meile et al. (2011), Fig. 4 (Ahmed 1984 Fig. 4: ≈ 0.285) | `0.299` *(±15%)* | `0.345` (lift, not scored) | **Re-run pending** — old run had the rear stilts 172 mm out of place (body `0.297`) | [old results](ahmed_25deg/results.json) |
| `ahmed_35deg` | Bluff body | Meile et al. (2011), Fig. 4 (Ahmed 1984 Fig. 4: ≈ 0.258) | `0.279` *(±10%)* | `0.004` (lift, not scored) | **Re-run pending** — old run had the rear stilts 172 mm out of place (body `0.288`, not converged) | [old results](ahmed_35deg/results.json) |
| `naca0012_wing_a8` | 3D Wing (free air) | Theory estimate, not measured: Abbott & von Doenhoff 2D data + AR=6 lifting-line | `0.044` *(±20%)* | `0.625` *(±10%)* | **PASS** — `Cd=0.0395` (`-10.2%`), `Cl=0.5785` (`-7.4%`) | [results](naca0012_wing_a8/results.json) · [plot](naca0012_wing_a8/convergence.png) |
| `naca4412_ground_h015` | Regression check (ground-effect wing) | None — estimated reference, not measured data ($h/c=0.15$) | — | `1.25` *(±25%, estimate)* | **PASS** (regression only) — `Cl=1.0191` (`-18.5%`), `Cd=0.0661`, `L/D=15.43` | [results](naca4412_ground_h015/results.json) · [plot](naca4412_ground_h015/convergence.png) |
| `tyrrell026_ground_h0448` | Ground-effect wing | Zerihan (2001) / Zerihan & Zhang (2000) | `0.037` *(±20%)* | `0.91` *(±10%)* | Not yet run | — |
| `tyrrell026_ground_h0224` | Ground-effect wing | Zerihan (2001) / Zerihan & Zhang (2000) | `0.047` *(±20%)* | `1.19` *(±10%)* | Not yet run | — |
| `tyrrell026_ground_h0112` | Ground-effect wing | Zerihan (2001), downforce peak | `0.066` *(±20%)* | `1.39` *(±10%)* | Not yet run | — |

Ahmed $C_d$ is scored on the **body only** (`reference.force_parts: ["ahmed_body"]`): Ahmed et al. (1984) and Meile et al. (2011) both measured the stilts' tare drag separately and subtracted it. Each `results.json` holds the body value as `cd_sim` and the total as `cd_total`.

**Ahmed results are being re-run.** The Ahmed geometry before 2026-12-04 put the rear stilts 200 mm from the base instead of 372 mm (Ahmed et al. 1984 Fig. 1 and Meile et al. 2011 Fig. 1 both place them 202 mm and 672 mm behind the nose), so the four recorded Ahmed `results.json` files and their plots come from the wrong geometry and are kept only until the re-run replaces them. The two NACA benchmarks were run on 2026-12-02/03 at commit `31450a0` (16 h walltime) and are unaffected.

How to read "not converged": the run reached its `endTime` before the monitor's ±0.5 % window criterion was met. In the old Ahmed runs drag had settled (under 0.1 % change over the last 200 iterations at 0° and 12.5°, 0.5 % at 35°), but downforce had not: its swing over the last 200 iterations was about ±2 % at 0° and 12.5°, and about ±8 % with a 12 % drift at 35°. `evaluate` scores the averaged forces, so a not-converged run can still be marked `passed`; treat such a pass as weaker evidence. Mesh verdicts of those runs: NACA 0012 *Marginal*, the others *Bad* for local defects (partial boundary layers on the Ahmed stilts and the 4412 endplate, a few near-zero-determinant cells, Ahmed max non-orthogonality 66.7°). The convergence plots and `validation_summary.png` are drawn by `plot_benchmarks.py` (step 5 below) and show $C_d$ on the scored basis, with the Ahmed total for comparison.

**Tolerances are our own choice**, not taken from the papers: they are set from the scatter between published measurements of the same case where there is one (e.g. Ahmed 0.285 vs Meile 0.299 at 25°) and from typical steady-RANS accuracy, and are listed in each `reference.json`.

---

## How to Run a Benchmark

### 1. List available benchmarks
```bash
python benchmarks/run_benchmark.py list
```

### 2. Generate a benchmark case
STLs are generated analytically in pure Python (strictly watertight manifold meshes) and passed directly into RapidFOAM's `build_case_from_dict()`:

```bash
# Default (standard fidelity, 16 cores):
python benchmarks/run_benchmark.py generate ahmed_35deg

# Quick test at fast fidelity:
python benchmarks/run_benchmark.py generate ahmed_35deg --fidelity fast --n-procs 8
```

This creates `cases/bench_ahmed_35deg/` with `Allrun.parallel`, `run.sh` (SLURM), and exact reference area (`Aref = 0.112032 m²`, full-body convention).

### 3. Solve locally or on HPC
```bash
cd cases/bench_ahmed_35deg
./Allrun.parallel
# or on SLURM:
sbatch run.sh
```

### 4. Evaluate & record results
Once the solve finishes, compare against `reference.json` and optionally record `results.json`:

```bash
python benchmarks/run_benchmark.py evaluate ahmed_35deg cases/bench_ahmed_35deg --record
```

### 5. Redraw the plots
After recording, redraw `<name>/convergence.png` and `validation_summary.png` from the recorded `results.json` files and the cases' force histories. It needs matplotlib (`pip install rapidfoam[plot]`). Only `case_config.json` and `postProcessing/forces*/` of each `bench_<name>` case are read, so copying those from the cluster is enough:

```bash
python benchmarks/plot_benchmarks.py --cases-root cases            # all benchmarks + summary
python benchmarks/plot_benchmarks.py --cases-root cases ahmed_35deg --no-summary
```

---

## Modeling Notes & Honest RANS Caveats

- **25° and 35° Ahmed references:** both are scored on Meile et al. (2011), measured at the same 40 m/s as the simulation (Cd 0.299 / CL 0.345 at 25°, Cd 0.279 / CL 0.004 at 35°, read from the labels on their Fig. 4). Ahmed et al. (1984) give 25° and 35° only as unlabelled points on their Fig. 4 (read as ≈ 0.285 and ≈ 0.258); these are kept in `cd_range` for comparison. The often-quoted 0.260 is Ahmed's 30° low-drag value (Table 1), not 35°. 25° lies just below the 30° drag peak, where the slant flow is sensitive to small changes, so it has the widest tolerance.
- **Ground boundary condition & stilts:** The Ahmed benchmark configs use `flow.ground_mode: "fixed"` (`noSlip` stationary wind-tunnel floor, matching Ahmed 1984 / Lienhart) and include the four cylindrical stilts (`ΔCd ≈ +0.0265`), because they shape the underbody flow. The references exclude the stilts — Ahmed et al. (1984): total drag "corrected for tare drag of stilts"; Meile et al. (2011): stilt tare loads measured with the model on a separate suspension and subtracted — so `evaluate` scores the body-only force object (`forces_ahmed_body`) via `reference.force_parts` and reports the total as `cd_total`. A missing part fails the benchmark instead of silently falling back to the total. The stilts are centred 31 mm inside the side edges (x = ±163.5 mm), 202 mm and 672 mm behind the nose, as in both papers' Fig. 1.
- **Reynolds number:** the benchmarks run at 40 m/s (Re<sub>L</sub> = 2.75 × 10⁶), the speed of Meile et al. (2011); Ahmed et al. (1984) measured at 60 m/s (Re<sub>L</sub> = 4.29 × 10⁶). Meile et al. report the 25° drag coefficient varying by about 13 % over 0.7–2.7 × 10⁶, so a few per cent of the Ahmed-only gap can be Reynolds-number effect.
- **`naca0012_wing_a8` reference is a theory estimate:** 2D section data (Abbott & von Doenhoff) corrected to the AR = 6 wing with lifting-line theory, not a 3D wind-tunnel measurement. The C<sub>L</sub> estimate is sound for an AR = 6 wing below stall. The C<sub>D</sub> estimate (0.044) is probably high: induced drag ≈ 0.021 plus fully-turbulent profile drag ≈ 0.012–0.014 gives ≈ 0.030–0.035, so the −10 % C<sub>D</sub> result may say more about the reference than about RapidFOAM.
- **`naca4412_ground_h015` is a regression check, not validation:** its reference (C<sub>L</sub> 1.25, accepted 1.0–1.6) is an estimate, not a published measurement, so a pass shows that moving-ground, wing + endplate meshing and per-part forces still work, not that the result is accurate. Validation against wind-tunnel data in ground effect is the `tyrrell026_ground_*` cases.
- **Tyrrell 026 wing in ground effect:** the single-element race-car front wing of Zerihan (2001, PhD thesis, University of Southampton; journal version Zerihan & Zhang, *J. Aircraft* 37(6), 2000): the 1998 Tyrrell 026 F1 main element at 80 % scale (chord 223.4 mm, span 1100 mm, 250 × 100 × 4 mm endplates) at the 1° reference incidence, 30 m/s over a moving belt (Re<sub>c</sub> ≈ 4.4 × 10⁵). The profile is the published coordinate table (`wing/profiles/tyrrell026.json`, thesis Table 2), with its 0.0073c blunt trailing edge. The three heights sample the downforce curve on its rise (h/c 0.448, 0.224) and at its peak (0.112). The cases are scored on the **transition-fixed** results (trip strips at x/c = 0.1), since steady `kOmegaSST` is fully turbulent; the free-transition wing peaks higher (C<sub>L</sub> 1.72 at h/c 0.082). Reference values are read from the thesis's Figure 21 to about ±0.01 C<sub>L</sub> and ±0.001 C<sub>D</sub>; the peak is also stated in its text (C<sub>L</sub> 1.39 at h/c 0.112). The whole curve is in each `reference.json` under `reference_curve`. Not fixed by the source: the endplate's exact placement (lower edge set 2 mm below the wing's lowest point, chord centred on the endplate). The tunnel walls and struts are not modelled. The thesis notes its tripped drag readings were less repeatable, hence the ±20 % C<sub>D</sub> tolerance.
- **CI vs. HPC:** GitHub Actions runs fast dry checks (`tests/test_benchmarks.py`) verifying watertight STL generation, `reference.json` provenance/schema, full OpenFOAM case dictionary generation, and evaluation scoring; full 3D RANS solves are run locally or on HPC and recorded via `--record`.
