# RapidFOAM Validation Benchmarks

Canonical external-aerodynamics benchmarks comparing RapidFOAM (`snappyHexMesh` + `simpleFoam`, SIMPLEC, k-ω SST) against published experimental wind-tunnel datasets.

---

## Validation Overview

![RapidFOAM OpenFOAM v2606 Validation Summary](validation_summary.png)

## Available Benchmarks

| Benchmark | Category | Published Reference | Ref $C_d$ | Ref $C_l$ | Recorded (OpenFOAM v2606) | Evidence |
| :--- | :--- | :--- | :---: | :---: | :--- | :---: |
| `ahmed_0deg` | Bluff body | Ahmed et al. (1984) | `0.250` *(±12%)* | — | Within tolerance, **not converged** — body `0.273` (`+9.3%`; with stilts `0.300`), stopped at endTime 2500 iters | [results](ahmed_0deg/results.json) · [plot](ahmed_0deg/convergence.png) |
| `ahmed_12_5deg` | Bluff body | Ahmed et al. (1984) | `0.230` *(±12%)* | — | **FAIL**, not converged — body `0.259` (`+12.4%`; with stilts `0.285`), stopped at endTime 2500 iters | [results](ahmed_12_5deg/results.json) · [plot](ahmed_12_5deg/convergence.png) |
| `ahmed_25deg` | Bluff body | Ahmed (1984) / Meile (2011) | `0.292` *(±15%)* | — | **PASS** — body `0.297` (`+1.6%`; with stilts `0.323`), `Cl=+0.382`, converged @ 1646 iters | [results](ahmed_25deg/results.json) · [plot](ahmed_25deg/convergence.png) |
| `ahmed_35deg` | Bluff body | Ahmed (1984) / Meile (2011) | `0.260` *(±10%)* | — | **FAIL**, not converged — body `0.288` (`+10.6%`; with stilts `0.314`), detached `Cl=+0.04`, stopped at endTime 3500 iters | [results](ahmed_35deg/results.json) · [plot](ahmed_35deg/convergence.png) |
| `naca0012_wing_a8` | 3D Wing (free air) | Abbott & von Doenhoff / AR=6 lifting-line | `0.044` *(±20%)* | `0.625` *(±10%)* | **PASS** — `Cd=0.0395` (`-10.2%`), `Cl=0.5785` (`-7.4%`) | [results](naca0012_wing_a8/results.json) · [plot](naca0012_wing_a8/convergence.png) |
| `naca4412_ground_h015` | Ground-effect wing | FSAE / RapidWing sanity case ($h/c=0.15$) | — | `1.25` *(±25%)* | **PASS** — `Cl=1.0191` (`-18.5%`), `Cd=0.0661`, `L/D=15.43` | [results](naca4412_ground_h015/results.json) · [plot](naca4412_ground_h015/convergence.png) |
| `tyrrell026_ground_h0448` | Ground-effect wing | Zerihan (2001) / Zerihan & Zhang (2000) | `0.037` *(±20%)* | `0.92` *(±10%)* | Not yet run | — |
| `tyrrell026_ground_h0224` | Ground-effect wing | Zerihan (2001) / Zerihan & Zhang (2000) | `0.047` *(±20%)* | `1.19` *(±10%)* | Not yet run | — |
| `tyrrell026_ground_h0112` | Ground-effect wing | Zerihan (2001), downforce peak | `0.066` *(±20%)* | `1.39` *(±10%)* | Not yet run | — |

Ahmed $C_d$ is scored on the **body only** (`reference.force_parts: ["ahmed_body"]`): Ahmed et al. (1984) and Meile et al. (2011) both measured the stilts' tare drag separately and subtracted it. Each `results.json` holds the body value as `cd_sim` and the total as `cd_total`.

The six recorded benchmarks (all but the Tyrrell 026 cases) were re-run on 2026-12-02/03 at commit `31450a0` (16 h walltime). Not converged means the run reached its `endTime` before the monitor's ±0.5 % criterion: drag had settled (under 0.1 % over the last 200 iterations at 0° and 12.5°, 0.5 % at 35°), but downforce kept a steady oscillation of about ±0.9 % (±1.7 % at 35°). `evaluate` scores tolerance on the averaged forces, so 0° counts as `passed` in its `results.json` with status `completed`. Mesh verdicts: NACA 0012 *Marginal*, the other five *Bad* for local defects (partial boundary layers on the Ahmed stilts and the 4412 endplate, a few near-zero-determinant cells, Ahmed max non-orthogonality 66.7°). The convergence plots and `validation_summary.png` are drawn from these runs by `plot_benchmarks.py` (see step 5 below) and show $C_d$ on the scored basis, with the Ahmed total for comparison.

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

- **35° vs. 25° Ahmed slant:** At **35°**, flow separates cleanly off the top slant edge, so steady-state `kOmegaSST` typically predicts drag consistently within ~3–8%. At **25°** (just below the 30° critical drag peak), linear steady RANS is well-known in literature to scatter by ~8–15% depending on whether slant reattachment and C-pillar vortices are captured. Running both validates both absolute drag and the 25° → 35° drag drop.
- **Ground boundary condition & stilts:** The Ahmed benchmark configs use `flow.ground_mode: "fixed"` (`noSlip` stationary wind-tunnel floor, matching Ahmed 1984 / Lienhart) and include the four cylindrical stilts (`ΔCd ≈ +0.0265`), because they shape the underbody flow. The references exclude the stilts — Ahmed et al. (1984): total drag "corrected for tare drag of stilts"; Meile et al. (2011): stilt tare loads measured with the model on a separate suspension and subtracted — so `evaluate` scores the body-only force object (`forces_ahmed_body`) via `reference.force_parts` and reports the total as `cd_total`. A missing part fails the benchmark instead of silently falling back to the total. Body-only drag tracks the Ahmed slant-angle polar (`0.276` @ 0°, min-drag `0.261` @ 12.5°, peak `0.297` @ 25°, detached wake `Cl ≈ 0.04` @ 35°), with the expected steady `kOmegaSST` base-pressure bias (`+0.02–0.04`) on separated wakes.
- **Reynolds number:** the benchmarks run at 40 m/s (Re<sub>L</sub> = 2.75 × 10⁶), the speed of Meile et al. (2011); Ahmed et al. (1984) measured at 60 m/s (Re<sub>L</sub> = 4.29 × 10⁶). Meile et al. report the 25° drag coefficient varying by about 13 % over 0.7–2.7 × 10⁶, so a few per cent of the Ahmed-only gap can be Reynolds-number effect.
- **Tyrrell 026 wing in ground effect:** the single-element race-car front wing of Zerihan (2001, PhD thesis, University of Southampton; journal version Zerihan & Zhang, *J. Aircraft* 37(6), 2000): the 1998 Tyrrell 026 F1 main element at 80 % scale (chord 223.4 mm, span 1100 mm, 250 × 100 × 4 mm endplates) at the 1° reference incidence, 30 m/s over a moving belt (Re<sub>c</sub> ≈ 4.4 × 10⁵). The profile is the published coordinate table (`wing/profiles/tyrrell026.json`, thesis Table 2), with its 0.0073c blunt trailing edge. The three heights sample the downforce curve on its rise (h/c 0.448, 0.224) and at its peak (0.112). The cases are scored on the **transition-fixed** results (trip strips at x/c = 0.1), since steady `kOmegaSST` is fully turbulent; the free-transition wing peaks higher (C<sub>L</sub> 1.72 at h/c 0.082). Reference values are read from the thesis's Figure 21 to about ±0.01 C<sub>L</sub> and ±0.001 C<sub>D</sub>; the peak is also stated in its text (C<sub>L</sub> 1.39 at h/c 0.112). The whole curve is in each `reference.json` under `reference_curve`. Not fixed by the source: the endplate's exact placement (lower edge set 2 mm below the wing's lowest point, chord centred on the endplate). The tunnel walls and struts are not modelled. The thesis notes its tripped drag readings were less repeatable, hence the ±20 % C<sub>D</sub> tolerance.
- **CI vs. HPC:** GitHub Actions runs fast dry checks (`tests/test_benchmarks.py`) verifying watertight STL generation, `reference.json` provenance/schema, full OpenFOAM case dictionary generation, and evaluation scoring; full 3D RANS solves are run locally or on HPC and recorded via `--record`.
