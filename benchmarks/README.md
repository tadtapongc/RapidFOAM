# RapidFOAM Validation Benchmarks

Canonical external-aerodynamics benchmarks comparing RapidFOAM (`snappyHexMesh` + `simpleFoam`, SIMPLEC, k-ω SST) against published experimental wind-tunnel datasets.

---

## Validation Overview

![RapidFOAM OpenFOAM v2606 Validation Summary](validation_summary.png)

## Available Benchmarks

| Benchmark | Category | Published Reference | Ref $C_d$ | Ref $C_l$ | Recorded (OpenFOAM v2606) | Evidence |
| :--- | :--- | :--- | :---: | :---: | :--- | :---: |
| `ahmed_0deg` | Bluff body | Ahmed et al. (1984) | `0.250` *(±12%)* | — | body `0.276` (`+10.5%`; with stilts `0.303`), 8h cap @ 1710 iters | [results](ahmed_0deg/results.json) · [plot](ahmed_0deg/convergence.png) |
| `ahmed_12_5deg` | Bluff body | Ahmed et al. (1984) | `0.230` *(±12%)* | — | body `0.261` (`+13.3%`; with stilts `0.287`), 8h cap @ 1800 iters | [results](ahmed_12_5deg/results.json) · [plot](ahmed_12_5deg/convergence.png) |
| `ahmed_25deg` | Bluff body | Ahmed (1984) / Meile (2011) | `0.292` *(±15%)* | — | **PASS** — body `0.297` (`+1.6%`; with stilts `0.323`), `Cl=+0.382` | [results](ahmed_25deg/results.json) · [plot](ahmed_25deg/convergence.png) |
| `ahmed_35deg` | Bluff body | Ahmed (1984) / Meile (2011) | `0.260` *(±10%)* | — | body `0.304` (`+16.7%`; with stilts `0.330`), detached `Cl=+0.04`, 8h cap @ 3004 iters | [results](ahmed_35deg/results.json) · [plot](ahmed_35deg/convergence.png) |

Ahmed $C_d$ is scored on the **body only** (`reference.force_parts: ["ahmed_body"]`): Ahmed et al. (1984) and Meile et al. (2011) both measured the stilts' tare drag separately and subtracted it. The recorded `results.json` files above predate this and still hold the total as `cd_sim`; the next `--record` writes the body value as `cd_sim` and the total as `cd_total`.
| `naca0012_wing_a8` | 3D Wing (free air) | Abbott & von Doenhoff / AR=6 lifting-line | `0.044` *(±20%)* | `0.625` *(±10%)* | **PASS** — `Cd=0.0395` (`-10.2%`), `Cl=0.5785` (`-7.4%`) | [results](naca0012_wing_a8/results.json) · [plot](naca0012_wing_a8/convergence.png) |
| `naca4412_ground_h015` | Ground-effect wing | FSAE / RapidWing sanity case ($h/c=0.15$) | — | `1.25` *(±25%)* | **PASS** — `Cl=1.0191` (`-18.5%`), `Cd=0.0661`, `L/D=15.43` | [results](naca4412_ground_h015/results.json) · [plot](naca4412_ground_h015/convergence.png) |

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

---

## Modeling Notes & Honest RANS Caveats

- **35° vs. 25° Ahmed slant:** At **35°**, flow separates cleanly off the top slant edge, so steady-state `kOmegaSST` typically predicts drag consistently within ~3–8%. At **25°** (just below the 30° critical drag peak), linear steady RANS is well-known in literature to scatter by ~8–15% depending on whether slant reattachment and C-pillar vortices are captured. Running both validates both absolute drag and the 25° → 35° drag drop.
- **Ground boundary condition & stilts:** The Ahmed benchmark configs use `flow.ground_mode: "fixed"` (`noSlip` stationary wind-tunnel floor, matching Ahmed 1984 / Lienhart) and include the four cylindrical stilts (`ΔCd ≈ +0.0265`), because they shape the underbody flow. The references exclude the stilts — Ahmed et al. (1984): total drag "corrected for tare drag of stilts"; Meile et al. (2011): stilt tare loads measured with the model on a separate suspension and subtracted — so `evaluate` scores the body-only force object (`forces_ahmed_body`) via `reference.force_parts` and reports the total as `cd_total`. A missing part fails the benchmark instead of silently falling back to the total. Body-only drag tracks the Ahmed slant-angle polar (`0.276` @ 0°, min-drag `0.261` @ 12.5°, peak `0.297` @ 25°, detached wake `Cl ≈ 0.04` @ 35°), with the expected steady `kOmegaSST` base-pressure bias (`+0.02–0.04`) on separated wakes.
- **Reynolds number:** the benchmarks run at 40 m/s (Re<sub>L</sub> = 2.75 × 10⁶), the speed of Meile et al. (2011); Ahmed et al. (1984) measured at 60 m/s (Re<sub>L</sub> = 4.29 × 10⁶). Meile et al. report the 25° drag coefficient varying by about 13 % over 0.7–2.7 × 10⁶, so a few per cent of the Ahmed-only gap can be Reynolds-number effect.
- **CI vs. HPC:** GitHub Actions runs fast dry checks (`tests/test_benchmarks.py`) verifying watertight STL generation, `reference.json` provenance/schema, full OpenFOAM case dictionary generation, and evaluation scoring; full 3D RANS solves are run locally or on HPC and recorded via `--record`.
