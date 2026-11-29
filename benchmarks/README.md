# RapidFOAM Validation Benchmarks

Canonical external-aerodynamics benchmarks comparing RapidFOAM (`snappyHexMesh` + `simpleFoam`, SIMPLEC, k-ω SST) against published experimental wind-tunnel datasets.

---

## Available Benchmarks

| Benchmark | Category | Published Reference | Ref $C_d$ | Ref $C_l$ | Status |
| :--- | :--- | :--- | :---: | :---: | :---: |
| `ahmed_0deg` | Bluff body | Ahmed et al. (1984) | `0.250` *(±12%)* | — | Pending |
| `ahmed_12_5deg` | Bluff body | Ahmed et al. (1984) | `0.230` *(±12%)* | — | Pending |
| `ahmed_25deg` | Bluff body | Ahmed (1984) / Meile (2011) | `0.292` *(±15%)* | — | Pending |
| `ahmed_35deg` | Bluff body | Ahmed (1984) / Meile (2011) | `0.260` *(±10%)* | — | Pending |
| `naca0012_wing_a8` | 3D Wing (free air) | Abbott & von Doenhoff / AR=6 lifting-line | `0.044` *(±20%)* | `0.625` *(±10%)* | Pending |
| `naca4412_ground_h015` | Ground-effect wing | FSAE / RapidWing sanity case ($h/c=0.15$) | — | `1.25` *(±25%)* | Pending |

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
- **Ground boundary condition:** RapidFOAM uses a moving ground wall (`flow.ground: true`), whereas the original Ahmed (1984) / Lienhart wind-tunnel experiments used a stationary floor with boundary-layer bleed.
- **CI vs. HPC:** GitHub Actions runs fast dry checks (`tests/test_benchmarks.py`) verifying watertight STL generation, `reference.json` provenance/schema, full OpenFOAM case dictionary generation, and evaluation scoring; full 3D RANS solves are run locally or on HPC and recorded via `--record`.
