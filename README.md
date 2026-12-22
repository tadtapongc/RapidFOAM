# RapidFOAM

[![CI](https://github.com/tadtapongc/RapidFOAM/actions/workflows/ci.yml/badge.svg)](https://github.com/tadtapongc/RapidFOAM/actions/workflows/ci.yml)
[![Latest Release](https://img.shields.io/github/v/release/tadtapongc/RapidFOAM?label=desktop%20app)](https://github.com/tadtapongc/RapidFOAM/releases/latest)
![Python 3.9–3.14](https://img.shields.io/badge/python-3.9%E2%80%933.14-blue)
![OpenFOAM v2606](https://img.shields.io/badge/OpenFOAM-v2606%20(ESI)-informational)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Turn a CAD model into a validated OpenFOAM® aerodynamics simulation — and know whether to trust the answer.**

RapidFOAM takes STL geometry (ASCII or binary) and a short JSON config and generates a complete, runnable
OpenFOAM case for external vehicle aerodynamics: wind-tunnel domain, `snappyHexMesh` mesh with
boundary layers, a conservative `simpleFoam` (SIMPLEC, k-ω SST) setup, and run scripts for a
workstation or a SLURM cluster. After the run it **measures** the result — forces and
coefficients, convergence, mesh quality, surface integrity and near-wall y+ — so problems are
reported instead of silently producing wrong numbers.

It is the aerodynamics pipeline of **Rapidamente Formula Student** (Chulalongkorn University),
used through a standalone **RapidFOAM Studio** desktop app (Windows & Linux), a browser UI, or
the command line.

![RapidFOAM Web Studio — Case setup](docs/screenshots/studio_case_setup.png)

<table>
  <tr>
    <td align="center" width="50%">
      <img alt="Telemetry — Trust verdict and KPIs" src="docs/screenshots/studio_telemetry_trust.png" />
      <br /><sub><b>Telemetry — Trust verdict &amp; KPIs</b> (usability checks, forces &amp; 2D aero load)</sub>
    </td>
    <td align="center" width="50%">
      <img alt="Telemetry — Convergence charts and residuals" src="docs/screenshots/studio_telemetry_charts.png" />
      <br /><sub><b>Telemetry — Convergence</b> (force history, coefficients &amp; residuals)</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img alt="Telemetry — Mesh quality and boundary layers" src="docs/screenshots/studio_mesh_quality.png" />
      <br /><sub><b>Mesh quality &amp; y+</b> (<code>checkMesh</code> metrics &amp; boundary-layer coverage)</sub>
    </td>
    <td align="center" width="50%">
      <img alt="Cluster and jobs — SLURM queue and node capacity" src="docs/screenshots/studio_cluster_jobs.png" />
      <br /><sub><b>Cluster &amp; jobs</b> (SLURM queue, QoS usage &amp; per-node free cores/memory)</sub>
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <img alt="Simulation cases archive" src="docs/screenshots/studio_archive.png" />
      <br /><sub><b>Simulation archive</b> (local &amp; cluster case overview)</sub>
    </td>
  </tr>
</table>

> OPENFOAM® is a registered trade mark of OpenCFD Limited. This project is not approved or endorsed
> by OpenCFD Limited — see the [trademark notice](#trademark-notice).

---

## Contents

- [How it works](#how-it-works)
- [Validation: how accurate is it?](#validation-how-accurate-is-it)
- [How correctness is checked](#how-correctness-is-checked)
- [Limitations](#limitations)
- [Quick start](#quick-start)
- [Installation](#installation)
- [Usage](#usage)
- [Configuration reference](#configuration-reference)
- [Near-wall y+ and boundary layers](#near-wall-y-and-boundary-layers)
- [Mesh quality and remediation](#mesh-quality-and-remediation)
- [Outputs, diagnostics and ParaView](#outputs-diagnostics-and-paraview)
- [Conventions](#conventions)
- [Repository structure](#repository-structure)
- [Development and testing](#development-and-testing)

---

## How it works

```mermaid
flowchart LR
    A["STL geometry<br/>+ JSON config"] --> B["Generate case<br/>(domain, mesh dicts,<br/>solver, scripts)"]
    B --> C["Run OpenFOAM<br/>(local MPI or SLURM)"]
    C --> D["Measure<br/>forces · convergence ·<br/>mesh · y+ · surface"]
    D --> E["Verdict<br/>+ telemetry"]
    C -. "auto-stop /<br/>divergence guard" .-> C
```

1. **Generate** — the domain is sized from the STL bounding box; mesh refinement (surfaces,
   feature edges, distance shells, near/far wake boxes, gap refinement) and boundary layers come
   from a fidelity preset (`fast` / `standard` / `fine`); every derived value is saved with the
   case in `case_config.json`.
2. **Run** — the generated scripts run `surfaceCheck` → `surfaceFeatureExtract` → `blockMesh` →
   `snappyHexMesh` (two passes: snap, then layers) → `checkMesh` → `potentialFoam` → `simpleFoam`.
   A background monitor stops the solver once forces settle, or stops it gracefully if it diverges.
3. **Measure** — parsers read the logs and `postProcessing/` output and give a verdict on each
   aspect. Nothing is assumed from the settings alone.

---

## Validation: how accurate is it?

RapidFOAM is checked against published wind-tunnel and theory data, with acceptance bands fixed
before each run and never widened afterwards; every result is recorded, pass or fail. The Ahmed and
wing geometry is analytic and watertight, generated in Python; the DrivAer car is the AutoCFD5 workshop
STL (not stored in git). Everything runs on OpenFOAM v2606. The Ahmed, NACA and DrivAer cases use the
`standard` preset; the Tyrrell and two-element wings use a wall-resolved mesh (first layer 15 µm; mean y⁺
1.5–2.0 on the Tyrrell wing, 1.3–7.1 on the two-element wing and flap). Full data, sources and convergence plots: [benchmarks/README.md](benchmarks/README.md)
(Part 1 is a plain-language overview, Part 2 the details).

![RapidFOAM validation summary](benchmarks/validation_summary.png)

| Benchmark | Reference | Measured | RapidFOAM | Error (band) | Result |
| :--- | :--- | :---: | :---: | :---: | :---: |
| Ahmed body, 0° slant | Wind tunnel (Ahmed 1984) | Cd 0.250 | Cd 0.268 | +7.3 % (±12 %) | ✅ Pass* |
| Ahmed body, 12.5° slant | Wind tunnel (Ahmed 1984) | Cd 0.230 | Cd 0.252 | +9.6 % (±12 %) | ✅ Pass* |
| Ahmed body, 25° slant | Wind tunnel (Meile 2011) | Cd 0.299 | Cd 0.296 | −0.9 % (±15 %) | ✅ Pass |
| Ahmed body, 35° slant | Wind tunnel (Meile 2011) | Cd 0.279 | Cd 0.282 | +1.0 % (±10 %) | ✅ Pass* |
| Tyrrell 026 wing, free air | Wind tunnel (Zerihan 2001) | Cl 0.69, Cd 0.0285 | Cl 0.617, Cd 0.0442 | −10.6 %, +55.3 % | ❌ Fail (Cl, Cd) |
| Tyrrell 026 wing, h/c 0.448 | Wind tunnel (Zerihan 2001) | Cl 0.91, Cd 0.037 | Cl 0.812, Cd 0.0463 | −10.8 %, +25.0 % | ❌ Fail (Cl, Cd) |
| Tyrrell 026 wing, h/c 0.224 | Wind tunnel (Zerihan 2001) | Cl 1.19, Cd 0.047 | Cl 1.072, Cd 0.0556 | −9.9 %, +18.3 % | ✅ Pass (only just) |
| Tyrrell 026 wing, h/c 0.112 | Wind tunnel (Zerihan 2001) | Cl 1.39, Cd 0.066 | Cl 1.240, Cd 0.0684 | −10.8 %, +3.6 % | ❌ Fail (Cl) |
| Zerihan double-element, datum, h/c 0.395 | Wind tunnel (Zerihan 2001, free trans.) | Cl 2.12, Cd 0.198 | Cl 1.929, Cd 0.2388 | −9.0 %, +20.6 % | ❌ Fail (Cd) |
| Zerihan double-element, datum, h/c 0.158 | Wind tunnel (Zerihan 2001, free trans.) | Cl 2.80, Cd 0.253 | Cl 2.460, Cd 0.2818 | −12.2 %, +11.4 % | ❌ Fail (Cl) |
| Zerihan double-element, flap −8.5°, h/c 0.395 | Wind tunnel (Zerihan 2001, free trans.) | Cl 1.46, Cd 0.102 | Cl 1.396, Cd 0.1336 | −4.4 %, +31.0 % | ❌ Fail (Cd) |
| DrivAer notchback full car (`standard`) | Wind tunnel (Hupertz 2021 / AutoCFD5) | Cd 0.255 | Cd 0.2775 | +8.8 % (±10 %) | ❌ Fail† (`usable=False`) |
| NACA 0012 wing, AR 6, α = 8° | Airfoil data + lifting-line theory | Cl 0.625, Cd 0.044 | Cl 0.579, Cd 0.0395 | −7.4 %, −10.2 % | ✅ Pass (theory estimate) |
| NACA 4412 in ground effect, h/c 0.15 | Engineering estimate (not a measurement) | Cl 1.25 | Cl 1.019 | −18.5 % (±25 %) | ✅ Pass (regression only) |

Tyrrell and Zerihan double-element bands are ±10 % on Cl and ±20 % on Cd (the double-element
measurements are free-transition, whereas k-ω SST is fully turbulent; height and flap-angle Cl
ratios match within 3.5–4.8 %). On DrivAer notchback (`standard` preset, split floor at
x = −2.339 m, 21.8 M cells), whole-car Cd (+8.8 %) sits within ±10 % (DrivAerML's SRS CFD is
+7.5 %), but the automated verdict is **Fail** (`usable=False`) because of local skewness (15.95)
and 5,628 self-intersections in the workshop STL.

The shipped presets are being tested as they are, across these geometries (stage 1 of the
[sensitivity studies](benchmarks/README-history.md#9-sensitivity-studies)). So far: `fast` passes Ahmed 25° drag
(+7.7 %); `standard` has not yet been run as a plain preset on the Ahmed body. On DrivAer, `standard`
brings drag inside ±10 % (+8.8 %) where `fast` misses it (+13.5 %), but neither run is usable (mesh
checks). On the Tyrrell wing both presets fail: they lose 12–23 % of the lift, in free air and close
to the ground. The `fine` runs are still on the cluster.

\* These runs reached their iteration limit (2500; 4500 at 35°) without meeting the monitor's
±0.5 % criterion and are recorded as `completed`, not converged. Body drag had settled (ε 0.09–0.12 %
over the last 200 iterations); downforce still oscillated (ε 1.1–4.2 %), as is typical of a steady solver
on an unsteady separated wake. The 0° and 12.5° cases run at 60 m/s, the speed of Ahmed's tunnel.

† The DrivAer run also reached its iteration limit (2500) and is recorded as `completed`: drag had
settled (ε 0.35 %), lift had not (ε 7.5 %). Its Fail comes from the mesh check (local skewness
15.95) and the self-intersecting workshop STL, not from the drag
value, which is inside its band.

Ahmed Cd is **body only**: both wind-tunnel sources measured the stilts' drag separately and
subtracted it, so RapidFOAM still meshes and solves the four stilts (they shape the underbody
flow) but scores only the body's forces. With the stilts the Cd values are about 0.025 higher
(0.292, 0.276, 0.323, 0.308 for 0°, 12.5°, 25°, 35°); each `results.json` keeps that as `cd_total`.

**What this means:**

- **Car-body drag is good**: within 10 % (0.9–9.6 %) at all four rear angles, while two wind tunnels
  that measured the same body differ by 5–8 %.
- **Ground effect is captured, absolute wing downforce is about 10 % low.** RapidFOAM's lift rises
  toward the ground by the same factor as the measurement (within 1 % at every height), but every
  value, free air included, is 9.9–10.8 % low. Geometry, incidence and coefficient definitions were
  checked against the thesis; the turbulence model and the unmodelled tunnel walls are the main
  suspects. Differences between heights or designs are more trustworthy than the absolute number.
- **Wings near the ground need a wall-resolved mesh.** On a y⁺ ≈ 30 wall-function mesh the wing lost
  downforce at the lowest height instead of gaining it; the y⁺ ≈ 1 mesh fixed that. For wings in ground effect, start from the
  benchmark's layer settings (26 layers from 15 µm, expansion 1.15, with `ground_layers`; see
  [`benchmarks/tyrrell026_ground_h0112/config.json`](benchmarks/tyrrell026_ground_h0112/config.json)).
  The `fine` preset also targets y⁺ ≈ 1 but uses 20 layers, no ground layers and was not the tested mesh.
- **Wing drag is over-predicted**: 4–25 % in ground effect and 55 % in free air, where the measured
  value is itself doubtful (about the same as the wing's induced drag alone).
- **Use RapidFOAM for comparing designs**, for example "does this wing change add downforce?". Treat
  absolute values with about ±10 % caution for downforce and more for drag. No mesh-size
  (grid-convergence) study has been done yet.

Reproduce any row yourself:

```bash
python benchmarks/run_benchmark.py list
python benchmarks/run_benchmark.py generate ahmed_25deg     # writes cases/bench_ahmed_25deg/
# solve it (./Allrun.parallel or sbatch run.sh), then:
python benchmarks/run_benchmark.py evaluate ahmed_25deg cases/bench_ahmed_25deg
```

---

## How correctness is checked

**Every run checks itself:**

| Check | When | What it catches |
| :--- | :--- | :--- |
| `surfaceCheck` gate | before meshing | open edges, self-intersections, illegal triangles, extra parts |
| Mesh-quality verdict | after meshing | non-orthogonality, skewness, aspect ratio, concave cells, layer dropout |
| First-layer coverage | after meshing | wetted faces with no prism layer (drives the y+ tail) |
| y+ check | after solving | realised near-wall y+ vs. the sizing target, per patch |
| Convergence monitor | during solving | stops when drag and downforce settle within ±0.5 % |
| Divergence guard | during solving | stops a blowing-up solve and keeps its last state (exit code 2) |

```bash
python read_forces.py --json    # one machine-readable verdict for forces, convergence, mesh, y+, surface
```

**The code itself is tested:**

- **Full Python and JSDOM test suites**, run in CI on Windows and Ubuntu with Python 3.9–3.14,
  plus ruff linting and a 65 % coverage gate.
- **Golden snapshots** pin the generated `blockMeshDict`, `snappyHexMeshDict`, run scripts and
  config byte for byte, so any change to generated output is caught and has to be a deliberate decision.
- **Architecture test** stops case generation and result measurement from depending on each other.
- **Equivalence tests** make sure the Studio preview shows exactly what the generator writes.
- **Regression tests** for each fixed bug.

---

## Limitations

Being honest about these is part of trusting the results:

- **Steady RANS only** (`simpleFoam`, k-ω SST). Unsteady wakes, transition and large separation
  are not resolved; see the bluff-body results above.
- **OpenFOAM v2606 (ESI/OpenCFD) only.** Other versions and the OpenFOAM Foundation builds are
  untested and may need dictionary edits.
- **STL in metres only.** ASCII and binary are both accepted; a binary file holds one part and takes its
  file name as its patch name.
- **y+ sizing is an estimate.** The flat-plate friction-velocity correlation is typically 30–40 %
  off on a real car; always check the realised values with `read_forces.py --yplus`.
- **Thirteen of the fourteen recorded benchmark meshes are rated *Bad* for real, local defects** (see
  [Mesh quality](#mesh-quality-and-remediation)). On the Ahmed and NACA 4412 cases the *Bad* rating
  comes from boundary layers that largely fail on thin appendages (30–36 % of the target layers on the
  Ahmed stilts when last measured, before the stilt-position correction, and 46 % on the 4412
  endplate; below 50 % counts as a hard failure); the Ahmed
  meshes also have a few near-zero-determinant cells and a non-orthogonality just over 65°. On the wall-resolved Tyrrell
  and Zerihan double-element meshes, relaxing the layer gate leaves poor decomposition tets
  (about 4000 faces in 5 M cells on Tyrrell). On DrivAer (`standard`, 21.8 M cells), local skewness
  reaches 15.95 alongside self-intersections in the workshop STL.
  The free-air NACA 0012 mesh is *Marginal*. All except DrivAer pass the solver-usability check, and the effect of
  these defects on the forces has not been isolated.
- **CI does not run OpenFOAM.** It checks case generation and the parsers; real solves are run on HPC
  and recorded in `benchmarks/`.
- Runtime estimates in the preset table are rough guidance, not benchmarks.

---

## Quick start

### Desktop app (recommended — no Python or terminal required)

Download the standalone **RapidFOAM Studio** desktop app (no Python or terminal needed; downloads
small binary delta updates automatically in the background and applies them on restart; stores your
`configs/`, `stl/`, and `cases/` in `Documents\RapidFOAM\` on Windows or `~/RapidFOAM/` on Linux):

- **Windows installer:** [RapidFOAMStudio-win-Setup.exe](https://github.com/tadtapongc/RapidFOAM/releases/latest/download/RapidFOAMStudio-win-Setup.exe) *(per-user install, Start Menu shortcut, automatic background updates)*
- **Windows portable:** [RapidFOAMStudio-win-Portable.zip](https://github.com/tadtapongc/RapidFOAM/releases/latest/download/RapidFOAMStudio-win-Portable.zip)
- **Linux:** [RapidFOAMStudio.AppImage](https://github.com/tadtapongc/RapidFOAM/releases/latest/download/RapidFOAMStudio.AppImage) *(`chmod +x RapidFOAMStudio.AppImage && ./RapidFOAMStudio.AppImage`)*
- **All releases & checksums:** [GitHub Releases](https://github.com/tadtapongc/RapidFOAM/releases/latest) (`SHA256SUMS.txt`)

**Connecting a club / HPC cluster:** Click the **Cluster** button in the top-right bar, optionally
import a shared `.rapidfoam-cluster.json` club profile (no credentials included), sign in with
password or SSH key, enable **1-click passwordless login** if desired, and choose or create your
**Member workspace**. RapidFOAM does not need to be installed on the cluster — generated cases
upload directly with SHA-256 STL caching.

### From source (CLI or browser Web Studio)

```bash
git clone https://github.com/tadtapongc/RapidFOAM.git
cd RapidFOAM
pip install -e ".[web,plot]"

rapidfoam-studio                                   # Web Studio at http://127.0.0.1:8000
# or, on the command line (put your STL in stl/ and list it in stl_files first):
python setup_case.py configs/config.json --dry-run # preview the derived settings
python setup_case.py configs/config.json           # write cases/<case_name>/
```

On Windows you can just double-click `run_app.bat` (Linux/macOS: `./run_app.sh`). It creates a
virtual environment, installs dependencies and opens the Studio.

---

## Installation

**Requirements:** Python 3.9+, and OpenFOAM v2606 wherever the case will run (your machine or the cluster).

```bash
pip install -e .              # core CLI only (no third-party dependencies)
pip install -e ".[web,plot]"  # + Web Studio (FastAPI, Paramiko) and plotting (matplotlib)
```

Console scripts:

| Command | Purpose |
| :--- | :--- |
| `rapidfoam-setup` (or `rapidfoam`) | generate a case |
| `rapidfoam-forces` | post-processing and verification |
| `rapidfoam-monitor` | standalone convergence auto-stop monitor |
| `rapidfoam-studio` (or `rapidfoam-web`) | Web Studio server (browser) |
| `rapidfoam-desktop` | standalone desktop Studio window (`pip install -e ".[desktop]"`) |

**OpenFOAM environment** is set in `configs/config.json` under `slurm`:

- `openfoam_source` — the OpenFOAM `bashrc`, e.g. `"$HOME/OpenFOAM/OpenFOAM-v2606/etc/bashrc"`.
- `openfoam_module` — environment modules to load on a cluster, e.g.
  `["GCC/11.3.0", "OpenMPI/4.1.4-GCC-11.3.0"]`, or `null` when sourcing directly.

---

## Usage

### Desktop & Web Studio

Launch the installed **RapidFOAM Studio** desktop app, or run from source:

```bash
rapidfoam-desktop       # standalone desktop window (pip install -e ".[desktop]")
rapidfoam-studio        # browser UI at http://127.0.0.1:8000 (--port, --no-browser, --restart)
```

1. **Upload geometry**: drop STL files (ASCII or binary) into the 3D viewer. Multiple parts (chassis, wings…)
   are shown together with per-part visibility toggles and a resizable viewport splitter.
2. **Configure**: set velocity, fidelity, ground clearance and symmetry. The yellow domain box
   updates live. The domain choice under Domain & ground is **Auto** (walls at multiples of the body's
   size), **Auto + blockage target** (sets `domain.blockage`, 0.5 % unless you change it, and moves the side
   and top walls out to meet it) or **Custom coordinates**. With plain Auto the readout still shows the
   blockage of the domain drawn. The frontal area is measured on the full STLs exactly as generation does
   and kept in the same cache (`cases/.cache/frontal_area.json`), so each STL version is measured once for
   both; the first time, the domain shows at once and the readout says it is measuring until the number is
   in (about 2 s for a 30 MB car, 8 s for the 650 MB DrivAer body). With a blockage target the walls depend
   on the area, so that first preview waits for it. The refinement boxes
   the mesher will use (near and far wake, ground gap, your own) are drawn too, coloured by level and
   labelled with their cell size; toggle them with **Boxes**. Under **Overrides → Refinement boxes**
   add your own (`mesh_params.extra_refinement_regions`): **New box around geometry** starts one, the
   corner and level fields redraw it as you type, and **Add / update box** keeps it.
3. **Run**: **Generate Case** writes `cases/<case_name>/`. **Cluster SSH** connects to a SLURM
   cluster (supporting shareable `.rapidfoam-cluster.json` profiles, 1-click Ed25519 key setup,
   per-member workspaces on shared accounts, and auto-connect), uploads the generated case directly
   with SHA-256 STL caching (no RapidFOAM install required on the cluster), and submits the job.
   You can cancel gracefully (with teammate-job guards), download finished cases atomically, and
   delete finished cases in your own workspace from the **Archive** tab.
4. **Monitor**: run-recipe and stage-timing strip (wall time & core-hours), force and residual
   histories, coefficients (Cd, Cl, Cs, moments), aero balance / centre of pressure, per-part
   build-up (drag/downforce share and pressure vs. viscous split), 2D/3D load views, inline
   boundary-layer histograms, and Mesh Quality and Surface panels. Coefficients can be recomputed
   with new reference values without re-running.

### Command line

**1. (Optional) create a starter workspace:** `python setup_case.py --init` creates `stl/`,
`cases/` and `configs/config.json`.

**2. Add geometry:** export **STL in metres** to `stl/`, e.g. `stl/my_wing.stl`. ASCII or binary both
work; binary is about 5× smaller and several times faster to read. The file name (without extension)
becomes the patch name.

**3. Configure:** only a few keys are needed; everything else has a tested default.

```json
{
  "case_name": "front_wing_v1",
  "stl_files": ["my_wing.stl"],
  "fidelity": "standard",
  "flow": { "velocity": 20.0, "direction": "-z", "ground_mode": "moving" },
  "outputs": { "drag_axis": "-z", "downforce_axis": "-y" },
  "domain_box": "auto",
  "symmetry_plane": 0.0,
  "parallel": { "n_procs": 16 }
}
```

[`configs/config.json`](configs/config.json) is a commented example of the common options; the table under [Configuration reference](#configuration-reference) lists more, and `DEFAULT_CONFIG` has them all.

**4. Preview, then generate:**

```bash
python setup_case.py configs/config.json --dry-run   # domain, cell sizes, layers, boundaries
python setup_case.py configs/config.json             # writes cases/front_wing_v1/
```

The case contains `0/`, `constant/`, `system/` and the scripts `Allrun.parallel` (MPI),
`Allrun` (serial), `Allclean` (reset), `run.sh` (SLURM) and `convergence_monitor.py`.

**5. Run:**

```bash
cd cases/front_wing_v1
./Allrun.parallel        # or: sbatch run.sh
```

**6. Post-process and verify:**

| Command | Result |
| :--- | :--- |
| `python read_forces.py [case_dir]` | force summary: drag, downforce, L/D, plus a y+ note |
| `--plot` / `--save` / `--live` | convergence plot (window, PNG, or live) |
| `--compare` | all cases in `cases/` side by side |
| `--check` | exit 0 if converged, 1 if not |
| `--yplus` | realised y+ vs. target (exit 2 if missed) |
| `--mesh` | mesh-quality verdict from `checkMesh` + snappy logs (exit 2 on concerns) |
| `--surface` | surface-integrity verdict from `surfaceCheck` (exit 2 on concerns) |
| `--grid` | grid-independence study across refinement levels |
| `--json` | forces, convergence, mesh, y+ and surface verdicts as one JSON document (not `--compare`, `--grid` or plots) |

**Grid-independence study:** `python setup_case.py configs/config.json --grid-refine [--run]`
writes three configs that differ only in `cells_per_length` (physics, layers and iterations
pinned). After solving, `read_forces.py --grid` reports the deltas, Richardson extrapolation, GCI
and a convergence verdict.

---

## Configuration reference

Keys starting with `_` are comments and are ignored. An `overrides` block is merged last. Every
value is validated on load, so out-of-range settings fail immediately instead of deep inside
OpenFOAM. Universal defaults live in `DEFAULT_CONFIG` in
[`src/rapidfoam/config.py`](src/rapidfoam/config.py); fidelity presets live in
[`src/rapidfoam/meshing/presets.py`](src/rapidfoam/meshing/presets.py), and geometry-derived
mesh/domain/layer defaults are derived under `src/rapidfoam/meshing/` (see
[wiki architecture](wiki/pages/architecture.md)).

| Parameter | Type | Description | Default |
| :--- | :--- | :--- | :--- |
| `case_name` | string | folder name under `cases/` | `"my_case"` |
| `stl_files` | list | STL file names in `stl/` | required |
| `fidelity` | string | `"fast"`, `"standard"` or `"fine"` | `"standard"` |
| `flow.velocity` | float | freestream speed, m/s | `16.67` (60 km/h) |
| `flow.direction` | string | direction the air travels (`"-z"`, `"+x"`, …) | `"-z"` |
| `flow.ground_mode` | string | ground BC: `"moving"` (moving road at freestream speed), `"fixed"` (no-slip tunnel floor), or `"slip"` (free air) | `"moving"` |
| `flow.ground_no_slip_start` | float / null | flow-axis coordinate (m) where no-slip/moving ground starts; ground upstream of it is split via `topoSet` + `createPatch` into a slip patch (`<ground>_upstream`) | unset |
| `flow.belt` | object / null | partial-width moving belt `{"min": [x,y,z], "max": [x,y,z]}` (up-axis extent ignored): ground faces inside move into `<ground>_belt` at the freestream speed, the rest stays fixed (needs `flow.ground_mode: "fixed"`; same `topoSet` + `createPatch` step) | unset |
| `fluid.nu` / `fluid.rho` | float | kinematic viscosity (m²/s) / density (kg/m³) | `1.516e-5` / `1.225` |
| `turbulence.model` | string | RAS model | `"kOmegaSST"` |
| `turbulence.intensity` / `nut_ratio` | float | freestream intensity / viscosity ratio | `0.005` / `10` |
| `outputs.drag_axis` / `downforce_axis` | string | reporting axes | `"-z"` / `"-y"` |
| `force_refs.Aref` / `lRef` / `CofR` | float / list | coefficient reference area, length, moment centre | `1.0` / `1.0` / `[0,0,0]` |
| `vehicle.wheelbase` / `front_weight_pct` | float | enables aero-balance output | `null` |
| `domain_box` | `"auto"` / object | auto-fit or explicit `{"min": […], "max": […]}` | `"auto"` |
| `domain.upstream_factor` / `downstream_factor` / `lateral_factor` / `top_factor` | float | auto-domain padding in body lengths, widths and heights | `4` / `8` / `4` / `4` |
| `domain.blockage` | float / null | opt-in: move the auto domain's side and top walls out (same clearance from the body on each, never inward) until the body's frontal area inside the domain ÷ the domain cross-section ≤ this fraction, e.g. `0.005`; the area is rasterised from the STLs and recorded in `case_config.json` (`domain_blockage`) and remembered per STL version in `cases/.cache/frontal_area.json`. Ignored with an explicit `domain_box` | `null` |
| `domain_faces` | object | role of each box face (`inlet`, `outlet`, `ground`, `farField`, `symmetry`) | derived |
| `symmetry_plane` | float / null | symmetry coordinate for a half model | `null` |
| `wheels.parts` | list | wheel STL stems, or objects `{"stl", "rotating", "centre", "axis", "radius"}`. A rotating part (default) gets `rotatingWallVelocity` with ω = U / r so the tread moves with the ground; it must hold one wheel. Centre, axis and radius are derived from the STL bounding box (radius = half its length along the flow, axis = flow × up) unless given | unset |
| `wheels.include_in_forces` | bool | `false` leaves the wheels out of the total `forces`/`forceCoeffs` (a balance that does not weigh independently supported wheels); per-part `forces_<stem>` are still written | `true` |
| `wheels.contact.plinth` | bool | generate a contact plinth under each tyre footprint (the tyre is sliced at the plinth height, the section's convex hull is extruded to the floor) plus a refinement box around it; removes the tyre/ground wedge that gives extreme skewness. Plinth walls move with the ground under them | `false` |
| `wheels.contact.height` / `refinement_level` | float / int | plinth height (m) / refinement level at the contact | 2 % of the tyre radius / coarsest level with ≥ 3 cells across the height |
| `ground_clearance` | float | gap below the lowest STL point, m | lowest vertex |
| `ground_plane` | float | absolute ground coordinate (wins over clearance; used only when a face is the ground) | `null` |
| `parallel.n_procs` | int | MPI ranks | `10` |
| `parallel.method` | string | decomposition method | `"scotch"` |
| `slurm.*` | — | `qos`, `partition`, `nodes`, `time`, `mem_per_cpu`, `exclude`, `nodelist` (pin the job to one node; SLURM must use every listed node, so it may name at most `nodes` nodes), `exclusive` (whole node, no other jobs, for timed runs; off), OpenFOAM env | see example |
| `solver.end_time` | int | maximum iterations | preset |
| `solver.write_interval` | int | iterations between field writes (must be below `end_time`) | preset |
| `solver.reconstruct` | string | `"latest"`, `"all"` or `"none"` (keeps `postProcessing/` only; a run stopped early other than by the convergence monitor also keeps `processor*/`, so it can be restarted) | `"latest"` |
| `monitor.threshold` / `window` / `min_iters` | float / int | auto-stop band (%), window, minimum iterations | `0.5` / `200` / `300` |
| `monitor.interval` / `blowup_factor` / `blowup_window` | int / float / int | polling period (s) / divergence multiplier over the rolling median (≤ 0 disables) / median window | `10` / `50` / `50` |
| `monitor.fail_on_divergence` | bool | exit code 2 when the divergence guard fires | `true` |
| `monitor.rule` / `block_iters` / `n_blocks` | str / int / int | stop rule: `"window"` (scatter and drift over `window`) or `"blocks"` (half the range of the last `n_blocks` averages of `block_iters` iterations below `threshold` %; stops runs whose lift oscillates around a settled average) | `"window"` / `100` / `5` |
| `surface_check.enabled` / `enforce` | bool | run `surfaceCheck` / abort on a defect | `true` / `false` |
| `surface_check.check_self_intersection` / `allow_open` | bool | self-intersection test / allow an open surface without symmetry | `true` / `false` |
| `mesh_check.stop_on_invalid_cells` | bool | stop before the solver when checkMesh finds zero- or negative-volume cells (no valid result is possible on such a mesh); `false` runs the solve anyway, for inspection | `true` |
| `mesh_params.auto_gap` | bool | `gapLevel` refinement (4 cells across narrow gaps) | `true` |
| `mesh_params.auto_size` | bool | per-part surface/edge levels from each part's feature size | `false` |
| `mesh_params.auto_feature_angle` | bool | derive `resolveFeatureAngle` from STL creases | `false` |
| `mesh_params.grading` / `grading_ratio` | string, list / float | background grading `"off"`, `"auto"` (grade toward the ground/symmetry planes from the first cell), `"core"` (keep cells uniform and cubic over everything refined plus 4 cells, then grade outward on all three axes, upstream and downstream included) or `[gx,gy,gz]` / far-near ratio (cell-to-cell growth capped at ≤ 1.20×) | `"off"` / `8.0` |
| `mesh_params.near_wake_length` / `far_wake_length` | float | wake box lengths, m (or `*_factor` × the model's length along the flow) | max(0.4 m, 1.2 × flow length) / max(1.0 m, 3.5 × flow length) |
| `mesh_params.wake_padding_floors` | string | smallest side/top padding of the near and far wake boxes (0.10 / 0.15 / 0.20 / 0.25): `"absolute"` reads them as metres, `"relative"` as multiples of the model's length along the flow, so small and large models get the same proportions | `"absolute"` |
| `mesh_params.extra_refinement_regions` | list | extra `searchableBox` regions (optional gap level); `{name, min, max, level}` each, editable in the Studio under Overrides → Refinement boxes | `[]` |
| `mesh_params.ground_gap` | object | opt-in box refining the gap between the body's underside and the ground: `enabled`, `level` (null: `surface_level[0]`), `parts` (null: every STL except wheels; leave supports such as stilts out), `max_gap_ratio` (applied only when the smallest gap / flow length is below this), `height_cap_ratio` (box top ≤ lowest underside + this × parts height), `grid` (underside sample columns). `enabled`, `level` and `parts` are also in the Studio under Overrides → Refinement boxes | `enabled: false`, `0.5`, `0.3`, `[64, 32]` |
| `mesh_regions.<stem>` | object | per-part `surface_level`, `edge_level`, `n_layers` (0 = none), `gap_level`, `gap_mode` | — |
| `mesh_params.cells_per_length` | float | base cell = longest STL extent / this (5–100) | preset (28 / 30 / 37.5) |
| `mesh_params.base_cell_size` | float | background cell size, m (wins over `cells_per_length`) | from `cells_per_length` |
| `mesh_params.surface_level` / `edge_level` | list / int | refinement levels on surfaces `[min, max]` / on feature edges | preset |
| `mesh_params.nCellsBetweenLevels` | int | buffer cells between refinement levels | `3` |
| `layers.n_layers` / `expansion_ratio` | int / float | prism layers per wall / growth ratio | preset |
| `layers.y_plus_target` | float / null | near-wall y+ target (0.1–200); sets the first layer from a flat-plate estimate; the preset value is skipped if you set `first_layer_thickness` | preset (30 / 30 / 1) |
| `layers.relativeSizes` / `first_layer_thickness` / `min_thickness` | bool / float | thickness units (fraction of cell or metres) / first layer / minimum (used when no y+ target) | `true` / `0.3` / `0.05` |
| `layers.ground_layers` / `ground_n_layers` | bool / int | prism layers on the moving ground / how many | `false` / `2` |
| `layers.two_pass` | bool | snap first, then add layers with a separate gate | `true` |
| `layers.min_thickness_ratio` | float | fraction of first layer kept as `minThickness` (1.0 = full first layer only; <1 allows partial stacks) | `1.0` |
| `layers.maxFaceThicknessRatio` | float | max layer thickness relative to the local face | `0.5` |
| `layers.y_plus_fit` | bool | raise `maxFaceThicknessRatio` (≤ 0.8) to reach the y+ target | `false` |
| `layers.y_plus_correlation` | string | skin-friction law for the y+ estimate: `"auto"` (laminar Blasius below Re 5×10⁵ on the model's flow length, turbulent above) or `"turbulent"` (turbulent at every Re, for fully turbulent runs of small models) | `"auto"` |
| `layers.y_plus_infeasible` | string | when the y+ target's first layer cannot be built: `"clamp"` builds the thinner layer and reports it, `"error"` refuses to generate the case | `"clamp"` |
| `layers.max_stack_m` | float | cap on total layer-stack thickness, m (stops layers colliding in slot gaps) | unset |
| `mesh_quality.layering_relaxed` | object | quality gate for the layer pass | `maxNonOrtho 65`, `maxInternalSkewness 5`; `fine` also sets `minDeterminant 1e-6`, `minVol 1e-20`, `minTetQuality -1e30` |
| `mesh_quality.verdict_bands` | object | good/caution thresholds for the verdict | see `config.py`; `fine` sets `max_aspect_ratio` good 500, caution 1000 unless you set any band |
| `field_outputs.*` | bool | `wall_shear_stress`, `y_plus`, `field_min_max` (on), `vorticity`, `y_plus_distribution` (off) | — |

Expert sections (`schemes`, `relaxation`, `linear_solvers`, `simple`, `snap`, `potential_flow`,
`grid_study`) are left out of the example config, and `mesh_quality` and `feature_extract` appear
there only as commented-out blocks; all are still validated.

### Fidelity presets

| Preset | Base cell* | Surface levels | Edge level | Layers | y+ target | Max iterations | Measured cells** | Measured wall time** |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `fast` | L / 28 | 3–4 | 4 | 8 | ~30 | 1600 | 0.5–1.9 M measured | 6–50 min measured |
| `standard` | L / 30 | 4–5 | 6 | 8 | ~30 | 2500 | 3.5–8.4 M (Tyrrell wing); 21.8 M (DrivAer) | 1.0–2.1 h on 16 cores; 14.9 h on 32 cores |
| `fine` | L / 37.5 | 4–5 | 7 | 20 | ~1 | 2500 | not measured yet | not measured yet |

\* L = longest STL extent (0.15 / 0.10 / 0.08 m for a ~3 m car). \*\* Ranges come from
`FIDELITY_PRESETS` in [`src/rapidfoam/meshing/presets.py`](src/rapidfoam/meshing/presets.py);
calibration evidence is in the preset comments and
[`benchmarks/README-history.md` §9](benchmarks/README-history.md#9-sensitivity-studies): `fast` was rebuilt in
`search_fast_r2`, `standard` uses Stage 1 measured runs, and `fine` has no plain-preset measured
run yet. Cell count grows with geometry size and detail, and wall time also with cores and
convergence, so treat these as examples, not predictions. The earlier estimates in this table
(~9–13 M cells and ~1–2 h for `standard` on a full car) were not based on runs and were too low.

---

## Near-wall y+ and boundary layers

Layer sizing is driven by a **y+ target**, not a raw thickness. From velocity, viscosity and model
length, RapidFOAM estimates a flat-plate friction velocity `u_τ` and converts the target into an
absolute first-cell height, `Δ₁ = 2 · y+ · ν / u_τ`.

**Pick a regime and hit it.** For k-ω SST the first cell should sit at y+ ≈ 1 (sublayer) or
30–100 (log layer); the 5–30 buffer region is neither. The presets follow this:

| Preset | Regime | y+ target | Layers | Growth |
| :--- | :--- | :--- | :--- | :--- |
| `fast` | wall function | ~30 | 8 | 1.15 |
| `standard` | wall function | ~30 | 8 | 1.1 |
| `fine` | low y+ | ~1 | 20 | 1.1 |

All presets use Spalding-type wall functions (`nutUSpaldingWallFunction`, `omegaWallFunction`,
`kqRWallFunction`), which are valid across the whole y+ range. So `fine` is a *low-y+* mesh rather
than a classical low-Re setup.

**Thin-layer gate (`fine`).** A micron-scale first layer on a millimetre surface face makes very flat
prisms, which snappyHexMesh's default determinant, volume and tet-quality checks reject. On a wing in
ground effect the default gate kept layers on 55 % of the faces (none on the ground) against 92 % with
the relaxed checks. `fine` therefore sets `minDeterminant 1e-6`, `minVol 1e-20` and
`minTetQuality -1e30` in `mesh_quality.layering_relaxed`, which applies to the layer pass only: the
castellate/snap pass keeps the default gate, and the angle, skewness and concavity limits of the
layer pass are unchanged. Any of these keys you set yourself wins. `checkMesh` will still report the
flat prism cells as "small determinant"; that is expected for a y+ ~ 1 stack.
`minTetQuality` is switched off, so checkMesh may also report faces with poor decomposition tets
(4020 faces in a 5.2 M-cell Tyrrell wing mesh). `simpleFoam`'s finite-volume equations do not use the
tet decomposition; keeping the check at `1e-30` removed those faces but thinned the stack (wing
21 instead of 24 of 26 layers, endplates 11 instead of 13), so the preset trades them for layers.

**Aspect-ratio band (`fine`).** The default verdict band (good 50, caution 100) assumes a
wall-function first layer; a 15 µm layer on a 1.25 mm face is already ~83. `fine` grades aspect
ratio with good 500 and caution 1000 (checkMesh's own limit). If you set any
`mesh_quality.verdict_bands` yourself, the preset leaves all bands to you.

**Clamping.** `snappyHexMesh` won't build a layer thicker than `maxFaceThicknessRatio` × the local
face, so a thick (high-y+) first cell next to a fine surface cell gets clamped. The CLI and Studio
report the y+ you'll actually get and warn when the shortfall matters. `layers.y_plus_fit: true` raises the
ratio (up to 0.8) to meet the target instead, at some cost to layer coverage.

**Verify, don't assume.** The `u_τ` estimate is typically 30–40 % off locally, and short elements
(flaps, gurneys, endplates) see higher y+ than the whole-car estimate:

```bash
python read_forces.py --yplus
```

**Per-part refinement.** With `mesh_params.auto_size`, each STL's surface and edge level comes
from its own feature size, so a large smooth part stays coarse and a small bracket refines. Manual
overrides by STL name win over everything:

```json
"mesh_regions": {
  "rear_wing":        { "surface_level": [4, 6], "edge_level": 7, "n_layers": 12 },
  "internal_bracket": { "n_layers": 0 }
}
```

---

## Mesh quality and remediation

Meshing is **fixed preset + measurement**: the generator writes a predictable mesh, and the
diagnostics report what actually happened. Heuristics that would change the mesh unpredictably
(`auto_size`, `auto_feature_angle`, `grading`, `y_plus_fit`) are **off by default**.

**Two-pass layering** (`layers.two_pass`, on by default): pass 1 refines and snaps, pass 2
adds layers using a separate, slightly relaxed quality gate (`system/snappyHexMeshDict_layering`,
default `maxNonOrtho 65, maxBoundarySkewness 22, maxInternalSkewness 5, maxConcave 82`). This
stops snappy from removing prism layers while it repairs cells. It costs ~30–80 % more meshing time.
The final mesh is judged against the gate that produced it.

**Layer coverage tiers:** ≥ 90 % of the target stack is healthy, 50–90 % is a partial stack (normal
on complex geometry, warns), below 50 % is dropout. A full stack below 70 % of the requested
thickness warns separately. **First-layer coverage** (faces with at least one prism) is also
reported, because the per-patch average hides bare faces.

**Concave cells** are judged as a share of all cells. `checkMesh -allGeometry` flags the cells
`snappyHexMesh` creates at every refinement-level change, so a healthy mesh always has some
(typically ~0.5–3 %). Up to 3 % is good, 3–10 % warns, above 10 % is flagged. Tune it with
`mesh_quality.verdict_bands.concave_cells`. checkMesh's "Failed N mesh checks" only makes the verdict
*Bad* when a failure isn't already graded by a metric band (for example face pyramids or bad
decomposition tets). Concave cells, small determinant, small interpolation weight, small volume ratio
and highly skew faces are judged by their own bands instead. On 48 real RapidFOAM wing meshes, concave
cells were 2.2–2.5 % every time; most rated *Marginal* because of a few near-zero-determinant cells, and
the few with bad decomposition tets rated *Bad*.

When `checkMesh` flags something, change **one** setting and re-mesh:

| Finding | Likely cause | Adjustment |
| :--- | :--- | :--- |
| High non-orthogonality | big cell-size jumps | raise `mesh_params.nCellsBetweenLevels` (3 → 4), lower surface/edge levels, disable `grading` |
| High skewness | layers too thick, aggressive snapping | lower `layers.maxFaceThicknessRatio`, raise `snap.nSolveIter` / `nRelaxIter` |
| High aspect ratio | thick first layer vs. finest cell | reduce first-layer thickness, disable `grading` |
| Layer dropout (< 50 %) | first layer too thick for small faces | raise `maxFaceThicknessRatio`, lower `layers.min_thickness_ratio`, or raise `surface_level` |
| Concave cells / illegal faces | open or self-intersecting STL | repair the geometry (`read_forces.py --surface`) |
| Small cell determinant | degenerate cells after smoothing | raise `mesh_quality.errorReduction` / `nSmoothScale`, repair geometry |

### Solver stability

The numerics are deliberately conservative: bounded `limitedLinear 1` convection, cell-limited
gradients, `limited corrected 0.5` non-orthogonal correction, SIMPLEC with p/U relaxation 0.7 and
k/ω 0.5, and two non-orthogonal correctors. A healthy case solves p in 2–5 GAMG iterations and
converges in ~500–1500 iterations.

If a case still diverges, try these in order, one at a time:

| Order | Setting | Effect | Cost |
| :--- | :--- | :--- | :--- |
| 1 | `simple.nNonOrthogonalCorrectors: 3` | more accurate pressure on non-orthogonal meshes | ~+15 % runtime |
| 2 | `relaxation.equations.U: 0.6` | calmer momentum update | slower convergence |
| 3 | `schemes.div_U: "bounded Gauss upwind"` | first-order momentum, very robust | accuracy loss |

After a divergence stop, run `./Allclean` before restarting (otherwise `startFrom latestTime`
resumes from the diverged state), or point `startFrom` at the last good write.

---

## Outputs, diagnostics and ParaView

To open a case in ParaView, create an empty marker file in it (`touch case.foam`) and open that, or run `paraFoam`. Besides `U`, `p`, `k`, `omega`,
`nut`, the `field_outputs` section controls:

| Option | Output | Use |
| :--- | :--- | :--- |
| `wall_shear_stress` | `wallShearStress` surface field | skin friction and separation |
| `y_plus` | `yPlus` field | near-wall resolution map |
| `field_min_max` | `postProcessing/fieldMinMax/…` | maximum y+ value **and its location** |
| `vorticity` (opt-in) | `vorticity` volume field | wake and tip-vortex structure |
| `y_plus_distribution` (opt-in) | `postProcessing/yPlusSurfaces/…` (wall y+ with face geometry) | area-weighted y+ distribution in the case summary: share of wall area below 5, in the 5–30 buffer layer, 30–300 and above, and percentiles |

`p` is **kinematic** (m²/s²): multiply by ρ for pascals; `Cp = p / (½ U∞²)`. Multi-part cases
also write `forces_<part>`, shown as the per-component build-up table in the Studio.

---

## Conventions

- **Units and format:** STL in metres, ASCII or binary (one part per binary file; the case copy in
  `constant/triSurface` stays binary for binary inputs, with its 80-byte header replaced by a
  non-`solid` label; ASCII inputs stay ASCII). To scale a millimetre export:
  `surfaceTransformPoints -scale '(0.001 0.001 0.001)' in.stl out.stl`.
- **Axes (FSAE default):** flow `-z`, height `+y` (downforce `-y`), lateral `x`, symmetry at `x = 0`.
  Other orientations work by setting `flow.direction`, `outputs.drag_axis` and
  `outputs.downforce_axis`; inlet, outlet, ground and side faces follow automatically.
- **Symmetry:** a half model roughly halves the cell count; summaries report both the simulated
  half and the full-car (×2) values.
- **Auto-stop:** the monitor checks the forces every 10 s and writes `stopAt writeNow;` once drag and
  downforce stay within ±0.5 % over a 200-iteration window (after at least 300 iterations).
- **Divergence guard:** a force above 50× the median of its last 50 iterations stops the solver
  the same way and writes `monitor_status.json`.
- **Monitor forces are full-model:** on a symmetry (half-model) case the monitor's log lines and
  the N values in `monitor_status.json` are doubled to match the summaries; the file records the
  basis as `symmetry_factor` (2 for a half model, 1 otherwise). Percentages are unaffected.

---

## Repository structure

```text
RapidFOAM/
├── src/rapidfoam/
│   ├── config.py      # defaults, merging, validation
│   ├── cli.py         # command-line entry points
│   ├── core/          # axes, boundary faces, field maths, case-config reader
│   ├── geometry/      # streaming STL I/O (ASCII and binary) and statistics
│   ├── meshing/       # presets, domain, sizing, layers, quality limits, mesh writers
│   ├── casegen/       # case assembly: solver dicts, fields, run scripts
│   ├── runtime/       # scripts copied into cases / run on the cluster
│   ├── postproc/      # parsers and verdicts (forces, checkMesh, surfaceCheck, y+, grid study)
│   └── web/           # FastAPI Studio: desktop launcher, routers, services, SSH client, static JS UI
├── packaging/         # PyInstaller spec, Velopack desktop builder, app icons
├── tests/             # unit, regression, golden-snapshot and architecture tests; js/ for the front end
├── benchmarks/        # validation cases, reference data, recorded results
├── docs/              # Studio screenshots and posters
├── wiki/              # compiled project knowledge (agents; start with wiki/index.md)
├── configs/           # generic starter config (config.json) and templates
├── stl/, cases/       # your geometry and generated cases (git-ignored)
├── setup_case.py, read_forces.py, run_app.bat, run_app.sh
└── CHANGELOG.md, SECURITY.md
```

---

## Development and testing

```bash
python -m unittest discover -s tests   # Python suite (a few seconds)
ruff check src tests                   # lint (E, W, F, I, B; line length 120)
npm ci && npm test                     # front-end tests (Node 20+; CI uses 20)
```

Shell-script tests are skipped on Windows and run in CI on Ubuntu. If you change generated output on
purpose, regenerate the snapshots with `python tests/golden/regenerate.py` and review
`git diff tests/golden` before committing.

How the code fits together, design rules, and current verified conventions:
**[wiki/index.md](wiki/index.md)**. Release history: [CHANGELOG.md](CHANGELOG.md).

## Security & Release Verification

See [SECURITY.md](SECURITY.md) for vulnerability reporting, privacy guarantees, and how to verify
desktop release installers with `SHA256SUMS.txt`.

---

## Authors

- **Tadtapong C.** ([@tadtapongc](https://github.com/tadtapongc)) — creator and maintainer
- **Rapidamente Formula Student** (Chulalongkorn University) — Aerodynamics Division

## License

MIT — see [LICENSE](LICENSE).

### Trademark notice

OPENFOAM® is a registered trade mark of OpenCFD Limited, producer and distributor of the OpenFOAM
software via [www.openfoam.com](https://www.openfoam.com). This offering is not approved or endorsed
by OpenCFD Limited, producer and distributor of the OpenFOAM software via
[www.openfoam.com](https://www.openfoam.com), and owner of the OPENFOAM® and OpenCFD® trade marks.
