# RapidFOAM Validation Benchmarks

This report checks RapidFOAM's simulations against real wind-tunnel measurements. It has two parts:

- **[Part 1: Overview](#part-1-overview)**: the results and what they mean, in plain language.
- **[Part 2: Details](#part-2-details)**: the full method, sources, numbers and limitations, for checking or reproducing the work.

---

# Part 1: Overview

*Status on 2026-12-06.*

## What we test

We run RapidFOAM, with the same automatic meshing and settings a user gets, on shapes that have been measured carefully in wind tunnels, and compare its numbers with the measurements. There are four test shapes:

- **The Ahmed body**: a simplified car body, the standard test for car drag. It is tested with four angles of the sloped rear window (0°, 12.5°, 25° and 35°), which change the flow behind the car a lot.
- **The Tyrrell 026 front wing**: the main element of a 1998 Formula 1 front wing, measured in free air and at three heights above a moving ground. It tests downforce and how downforce grows as the wing gets closer to the ground (ground effect). The wind-tunnel model had its boundary layer tripped (transition fixed), which suits our fully turbulent model.
- **The same wing with a flap** (Zerihan's two-element wing), at two heights and two flap angles. It tests downforce and drag of a multi-element wing near the ground. These measurements were made with free transition (no trip), which our fully turbulent model does not reproduce, so they mainly test the trends.
- **The DrivAer notchback**: a full-size, detailed car model with wheels, the test for a real car shape. It tests whole-car drag (lift is reported, not scored).

Before running, each test gets an acceptance band around the measured value, for example ±10 %. A result inside the band is a **pass**. The bands are fixed in advance and are never widened after seeing a result.

## Results at a glance

| Test | What is compared | RapidFOAM vs wind tunnel | Verdict |
| :--- | :--- | :--- | :--- |
| Ahmed body, 4 rear angles | drag | within 0.9–9.6 % (three above, one below) | **4 of 4 pass** (3 runs had not fully settled, see below) |
| F1 wing, free air + 3 ground heights | downforce | 9.9–10.8 % low at every height | **1 of 4 pass**, and only just |
| F1 wing, same 4 runs | how much downforce grows near the ground | within 1 % | matches (not a scored test) |
| F1 wing, same 4 runs | drag | 4–55 % high | 2 of 4 within ±20 % |
| Wing with a flap, 3 cases (free transition) | downforce and drag | C<sub>L</sub> 4.4–12.2 % low (2 of 3 within ±10 %), C<sub>D</sub> 11.4–31.0 % high (1 of 3 within ±20 %); height/flap trends within 3.5–4.8 % | **0 of 3 pass** (each misses one of C<sub>L</sub> or C<sub>D</sub>) |
| DrivAer notchback full car (`standard`) | whole-car drag | C<sub>D</sub> +8.8 % (within ±10 %); lift +0.074 vs +0.087 measured | **FAIL (`usable=False`, unconverged)** — high local skewness + self-intersecting workshop STL |
| Two NACA wing checks | plausibility only (no wind-tunnel data) | — | pass |

![Validation summary: Ahmed drag by rear angle, Tyrrell and two-element wing downforce against ground height, wing drag, the DrivAer full car and the NACA checks](validation_summary.png)

*Top left: Ahmed drag (red = wind tunnel, green = RapidFOAM), on an angle axis drawn to scale; the two scored reference sources were measured at different speeds, so each, and the RapidFOAM values scored against it, is drawn as its own line; hollow circles are Ahmed's own 25° and 35° values, shown but not scored. Top middle: the single wing's downforce from free air to the lowest height, with the ±10 % band shaded; the three ground heights are to scale (each halves the one before) and free air sits apart behind an axis break, not joined to them. Top right: the wing with a flap, downforce against height: the measured curves for the datum and low flap settings with their ±10 % bands, broken where Zerihan reports a jump in the flow (h/c 0.237 for the datum flap), and our three runs as separate points (two heights for the datum flap, one for the low flap). Labels are green for a pass and red otherwise. Bottom: drag of both wings, the DrivAer full car (drag scored; lift drawn hatched because it is reported, not scored) and the NACA checks. In the bottom panels each bar is RapidFOAM as a percentage of the measured value, starting from 0 so bar heights compare fairly, the green box is its pass band, and the label judges that one number: a flap-wing case fails overall if either of its two bars fails. DrivAer's drag is inside its band, but the run is not usable (mesh checks), so it is labelled "in band, run not usable", not PASS. Grey bars are plausibility checks against a theory estimate or an engineering guess, not wind-tunnel validation.*

## What this means

- **Car-body drag is good.** RapidFOAM is within 10 % of the measurement (0.9–9.6 %) at all four rear angles. Two wind tunnels that measured the same body disagree with each other by 5–8 %, so this is close to as good as the comparison can show.
- **Ground effect is captured; absolute wing downforce is about 10 % low.** As the wing moves from free air to the lowest height, the measured downforce doubles. RapidFOAM's grows by the same factor, within 1 %, at every height. But every RapidFOAM value, including free air, is 9.9–10.8 % below the measurement. So on this wing, *differences* between heights (or designs) are more trustworthy than the absolute downforce number.
- **Wings near the ground need a very fine layer of cells at the surface.** With RapidFOAM's normal (`standard`) mesh, the wing lost downforce at the lowest height instead of gaining it. A much finer layer of cells next to the surface (first cell 15 µm thick, "y⁺ ≈ 1") fixed this. The `fine` fidelity preset aims for the same y⁺ ≈ 1 and now relaxes the same mesh checks that otherwise throw these thin cells away.
- **Wing drag is over-predicted** by 4–25 % near the ground and 55 % in free air. The measured free-air drag is itself doubtful: the thesis says those drag readings were not very repeatable, and the value is about the same as the drag this wing should have from producing lift alone (its induced drag), leaving almost nothing for skin friction.

## What is still open

- **Why wing downforce is 10 % low.** The wing shape, angle, heights and size have been checked against the original thesis and are correct. The likely causes are the turbulence model (the thesis author's own simulations of this wing changed by more than 10 % with the turbulence model), the wind-tunnel walls (not modelled), and the endplate position (not given exactly in the thesis).
- **Unsettled runs.** Three Ahmed runs and the DrivAer full-car run stopped at their iteration limit with drag settled (0.09–0.35 % over the last 200 iterations) but downforce/lift still swinging (1–7.5 %). Their drag is reliable; an unsettled run is still weaker evidence than a converged one.
- **Mesh-size error is not measured yet.** Each case was run on one mesh. Stage 1 preset studies are running on the cluster, followed by Stage 2 default checks and Stage 3 grid studies ([§9](#9-sensitivity-studies)); until then the numerical error cannot be separated from the modelling error.
- **Mesh quality and usability checks.** Thirteen of the fourteen recorded meshes are rated *Bad* for local defects. On DrivAer, `usable` is `false` because of high local skewness (15.95) and 5,628 self-intersections in the workshop STL. The boundary layers are also thin there: 81 % of the car's surface faces get at least one prism layer, but on average only 3.9 of 8 layers survive on the body and 1.6 of 8 on the wheels.

## Words used in this report

| Term | Meaning |
| :--- | :--- |
| C<sub>D</sub>, C<sub>L</sub> | drag and downforce coefficients: force divided by dynamic pressure and reference area, so results at different speeds and sizes can be compared |
| h/c | height of the wing above the ground divided by its chord (front-to-back length); smaller means closer to the ground |
| y⁺ | size of the first cell next to a wall, in units that depend on the flow; y⁺ ≈ 1 means fine enough to resolve the thin layer of slow air at the surface |
| converged | the forces stopped changing: they vary by less than 0.5 % over the last 200 iterations |
| tolerance | the pass band around the measured value, set before running |

---

# Part 2: Details

This part describes how RapidFOAM's automated pipeline (`snappyHexMesh` + `simpleFoam`, steady incompressible RANS, k-ω SST, OpenFOAM v2606) is compared with published wind-tunnel measurements of the Ahmed body [1–3] and a race-car front wing in free air and in ground effect, as a single element and with a flap [4, 5]. Every reference value is traced to a numbered figure, table or section of its source, and every case is generated from a script in this directory, so the whole comparison can be reproduced.

**Contents:** [1 Scope](#1-scope-and-terminology) · [2 Test matrix](#2-test-matrix) · [3 Reference data](#3-reference-data) · [4 Numerical method](#4-numerical-method) · [5 Evaluation procedure](#5-evaluation-procedure) · [6 Results](#6-results) · [7 Limitations](#7-limitations-and-open-issues) · [8 Reproducing](#8-reproducing-a-benchmark) · [References](#references)

## 1. Scope and terminology

Each case belongs to one of three classes, and only the first one is evidence of accuracy:

| Class | Meaning |
| :--- | :--- |
| **Validation** | Compared with a published wind-tunnel measurement of the same geometry at matching flow conditions. |
| **Theory estimate** | Compared with a value derived from theory and 2D section data, not a 3D measurement. This only checks plausibility. |
| **Regression check** | Compared with an engineering estimate. A pass shows the workflow (meshing, boundary conditions, per-part forces) still runs as before, not that the result is accurate. |

The pass/fail tolerances are **our own choice**, not taken from the sources (see [§5.3](#53-tolerances)). A "pass" means the result lies within a stated band around the measurement. It is not a formal validation metric in the sense of ASME V&V 20 [12], because no numerical-uncertainty estimate has been made yet ([§7](#7-limitations-and-open-issues)).

## 2. Test matrix

| Case | Class | Geometry | Re | Scored quantity | Reference | Source | Tolerance |
| :--- | :--- | :--- | :---: | :--- | :---: | :--- | :---: |
| `ahmed_0deg` | Validation | Ahmed body, 0° (squareback) | 4.29 × 10⁶ (L) | C<sub>D</sub>, body only | 0.250 | [1] Fig. 4 | ±12 % |
| `ahmed_12_5deg` | Validation | Ahmed body, 12.5° slant | 4.29 × 10⁶ (L) | C<sub>D</sub>, body only | 0.230 | [1] Table 1 | ±12 % |
| `ahmed_25deg` | Validation | Ahmed body, 25° slant | 2.75 × 10⁶ (L) | C<sub>D</sub>, body only | 0.299 | [2] Fig. 4 | ±15 % |
| `ahmed_35deg` | Validation | Ahmed body, 35° slant | 2.75 × 10⁶ (L) | C<sub>D</sub>, body only | 0.279 | [2] Fig. 4 | ±10 % |
| `tyrrell026_ground_h0448` | Validation | Tyrrell 026 wing + endplates, h/c = 0.448 | 4.42 × 10⁵ (c) | C<sub>L</sub>, C<sub>D</sub> | 0.91, 0.037 | [4] Fig. 21 | ±10 %, ±20 % |
| `tyrrell026_ground_h0224` | Validation | as above, h/c = 0.224 | 4.42 × 10⁵ (c) | C<sub>L</sub>, C<sub>D</sub> | 1.19, 0.047 | [4] Fig. 21 | ±10 %, ±20 % |
| `tyrrell026_ground_h0112` | Validation | as above, h/c = 0.112 (downforce peak) | 4.42 × 10⁵ (c) | C<sub>L</sub>, C<sub>D</sub> | 1.39, 0.066 | [4] Fig. 21, §6.3 | ±10 %, ±20 % |
| `tyrrell026_freestream` | Validation | as above, free air (h/c = 3.36) | 4.42 × 10⁵ (c) | C<sub>L</sub>, C<sub>D</sub> | 0.69, 0.0285 | [4] Fig. 20 | ±10 %, ±20 % |
| `zerihan_double_datum_h0395` | Validation (free transition) | Tyrrell 026 main element + flap, datum flap, h/c = 0.395 | 7.5 × 10⁵ (c) | C<sub>L</sub>, C<sub>D</sub> | 2.12, 0.198 | [4] Figs. 36b, 38a | ±10 %, ±20 % |
| `zerihan_double_datum_h0158` | Validation (free transition) | as above, h/c = 0.158 | 7.5 × 10⁵ (c) | C<sub>L</sub>, C<sub>D</sub> | 2.80, 0.253 | [4] Figs. 36b, 38a | ±10 %, ±20 % |
| `zerihan_double_low_h0395` | Validation (free transition) | as above, flap −8.5°, h/c = 0.395 | 7.5 × 10⁵ (c) | C<sub>L</sub>, C<sub>D</sub> | 1.46, 0.102 | [4] Figs. 36b, 38a | ±10 %, ±20 % |
| `windsor_squareback_nw` | Validation | Windsor body, square-back, no wheels, in the tunnel's working section | 3.00 × 10⁶ (L) | C<sub>D</sub>, body + pins | 0.307 | [15] Set A | ±10 % |
| `windsor_squareback_ww` | Validation | Windsor body, square-back, with stationary wheels, in the tunnel's working section | 3.03 × 10⁶ (L) | C<sub>D</sub>, body + pins + wheels | 0.389 | [15] Set A | ±10 % |
| `drivaer_notchback` | Validation (full car) | DrivAer notchback, closed cooling, static floor and wheels, full model | 1.19 × 10⁷ (L) | C<sub>D</sub>, whole car | 0.255 | [13] via [14] Table 1 | ±10 % |
| `naca0012_wing_a8` | Theory estimate | NACA 0012 rectangular wing, AR = 6, α = 8°, free air | 9.9 × 10⁵ (c) | C<sub>L</sub>, C<sub>D</sub> | 0.625, 0.044 | [6] + lifting line | ±10 %, ±20 % |
| `naca4412_ground_h015` | Regression check | Inverted NACA 4412 + endplates, h/c = 0.15 | 4.9 × 10⁵ (c) | C<sub>L</sub> | 1.25 | estimate (no source) | ±25 % |

Re is based on body length L or wing chord c (for the double-element wing, the combined chord of 380 mm). Each case's full provenance (citation, figure or table, extraction method, assumptions) is in its `reference.json`, under `sources` and `notes`.

## 3. Reference data

### 3.1 Ahmed body: Ahmed, Ramm & Faltin (1984) [1]

- **Model and facility:** 1.044 m model on four cylindrical stilts, measured at 60 m/s (Re<sub>L</sub> = 4.29 × 10⁶) over a fixed ground board in the 3 m × 3 m open-test-section wind tunnels at Göttingen.
- **Tare correction:** the drag is "corrected for tare drag of stilts" (§3), so the benchmarks score the body force alone ([§5.2](#52-scored-force-basis)).
- **How the values were taken:**
  - Values printed in the paper: C<sub>D</sub> 0.250 (0°, labelled on Fig. 4), 0.230 (12.5°, Table 1), 0.378 and 0.260 (30°, high-drag and low-drag states, Table 1).
  - Values read off the plot by us: 25° ≈ 0.285 and 35° ≈ 0.258, from unlabelled points on Fig. 4, to about ±0.003.
- **Caution:** the 0.260 often quoted for "35°" is the 30° low-drag value.
- **Scored at 0° and 12.5°,** where it is the only source. Those two benchmarks run at its conditions: 60 m/s with ν = 1.46 × 10⁻⁵ m²/s (ISA sea level, 15 °C), so Re<sub>L</sub> = 4.29 × 10⁶ as in the test.
- **Stilt positions:** Fig. 1 places the stilts 202 mm and 672 mm behind the nose, 163.5 mm either side of the centreline.

### 3.2 Ahmed body: Meile et al. (2011) [2]

- **Model and facility:** the same geometry, measured at 25° and 35° in the 2 m × 1.46 m closed tunnel of TU Graz (fixed floor, blockage 3.8 %) at Reynolds numbers up to 2.78 × 10⁶ (40 m/s), which is **the same speed as the 25° and 35° benchmarks**.
- **Tare correction:** tare loads of the stilts were "determined in separate measurements and subtracted" (§2).
- **Scored values,** printed on the bars of Fig. 4:
  - 25°: C<sub>D</sub> 0.299, C<sub>L</sub> 0.345 (positive up)
  - 35°: C<sub>D</sub> 0.279, C<sub>L</sub> 0.004
- **Reynolds-number sensitivity:** at 25° the drag coefficient varies by about 13 % over Re<sub>L</sub> = 0.7–2.7 × 10⁶ (Fig. 3).
- **Why Meile is scored at 25° and 35°:** it was measured at our Reynolds number and its values are printed. Ahmed's read-off values are kept in `cd_range`. The difference between the two sources (0.285 vs 0.299 at 25°, 0.258 vs 0.279 at 35°) is a useful measure of how much measurements of the same case scatter.

### 3.3 Ahmed body: Lienhart & Becker (2003) [3]

LDA and hot-wire measurements of the 25° and 35° wakes at 40 m/s. They report no force data, so they are cited only as the standard velocity-field dataset for a later comparison of wake profiles.

### 3.4 Tyrrell 026 wing in ground effect: Zerihan (2001) [4], Zerihan & Zhang (2000) [5]

- **Model:** the main element of the 1998 Tyrrell 026 F1 front wing, at 80 % scale:
  - chord 223.4 mm, span 1100 mm
  - 250 × 100 × 4 mm endplates
  - profile from the coordinates in thesis Table 2, with its 0.0073c blunt trailing edge (`wing/profiles/tyrrell026.json`)
  - incidence: the 1° reference incidence (3.45° true incidence)
- **Facility:** the University of Southampton 2.1 m × 1.7 m closed-jet tunnel with a moving belt, at 30 m/s (Re<sub>c</sub> = 0.430–0.462 × 10⁶). Free-stream turbulence intensity is 0.2 %, and h is measured to the wing's lowest point.
- **Transition state:** the benchmarks use the **transition-fixed** data (trip strips at x/c = 0.1, thesis §6, Fig. 21), because steady k-ω SST treats the boundary layer as turbulent everywhere. The free-transition wing [5] peaks higher (C<sub>L</sub> 1.72 at h/c 0.082).
- **How the values were taken:** read off Fig. 21 by fitting rings to the plotted markers, to about ±0.01 C<sub>L</sub> and ±0.001 C<sub>D</sub>. The peak value C<sub>L</sub> = 1.39 at h/c = 0.112 is also stated in the text (§6.3). The whole measured curve is stored in each `reference.json` under `reference_curve`.
- **Free air:** the thesis's free-air ("freestream") tests put the wing 750 mm above the floor (h/c = 3.36), near the centre of the tunnel (§2.7). The `tyrrell026_freestream` case models this height. Its reference is the transition-fixed lift curve and drag polar (Fig. 20): C<sub>L</sub> = 0.69 and C<sub>D</sub> = 0.0285 at the reference incidence, read the same way as Fig. 21. Together with the three ground heights, this tests the *change* in downforce from free air into ground effect, not just single values. The transition-fixed C<sub>L,max</sub> in free air is 1.22 at α = 9° (§6.2).
- **Incidence and height definitions:** quoted incidences are measured from a line at 2.45° to the chord line, so the reference incidence α = 1° is a true incidence of 3.45°, with the endplates parallel to the ground (§2.7). The height is set first, at quoted incidence 0°, and the wing is then rotated about the quarter chord. Its lowest point (x/c ≈ 0.2) moves by less than 0.001c (0.2 mm) for 1°, which is within the stated ±0.2 mm height-setting accuracy, so the benchmarks apply h directly at the reference incidence.
- **Measurement uncertainty (thesis Appendix C, free-transition wing):**
  - C<sub>L</sub> ±0.0028 on average, ±0.0052 at worst (Moffat root-sum-square, 95 %)
  - short-term repeatability ±0.0012
  - medium-term repeatability ±0.004
- **Drag caveat:** for the transition-fixed drag the thesis states that problems with the balance's drag component made the results "not as repeatable as found in other tests" (§6.3). This is why C<sub>D</sub> has a wider tolerance.

### 3.5 Double-element wing in ground effect: Zerihan (2001) [4]

- **Model:** the Tyrrell 026 main element of §3.4 plus a flap, both at 80 % scale and spanning the full 1100 mm:
  - flap chord 165.7 mm, whose rear 35 mm is only 1 mm thick
  - 400 × 170 × 4 mm endplates
  - all results use a combined chord c = 380 mm (aspect ratio 2.89, §2.2.2)
- **Geometry source:** the coordinates of both elements are published in one shared frame at the datum flap angle (Tables 3 and 4), so the slot is reproduced exactly as published (`wing/profiles/zerihan_de_*.json`). Table 3 is Table 2 rescaled to the combined chord, to within the printed rounding.
- **Flap angles:** other angles are rotations about x/c = 0.567, y/c = 0.076 (§8.1). The generator reproduces the stated main-element leading edge to flap trailing edge distances exactly: 378.9 mm at the datum, 381.5 mm at −8.5°.
- **Data:** forces from the same tunnel and balance, at 30 m/s (Re<sub>c</sub> ≈ 7.5 × 10⁵), with the main element at the reference incidence (α = 1°, 14.1° true incidence for the whole wing). Downforce comes from Fig. 36b and drag from Fig. 38a, read by the same marker-centring method. The lift peaks given in the text check the calibration: C<sub>L</sub> 3.028 at h/c 0.079 (datum) is read from the plot as 3.02 at 0.081.
- **Choice of cases:**
  - The datum-flap curve has a discontinuity at h/c = 0.237, a change of flow regime (§8.2). The datum cases therefore sit on smooth stretches on either side of it: 0.395 above, 0.158 below.
  - The −8.5° case uses the same height as the datum case at 0.395, to test the effect of flap angle (C<sub>L</sub> 2.12 vs 1.46). Its own discontinuity is at h/c = 0.171.
- **Transition caveat:** all double-element tests were run with **free transition** (§8.1); no tripped data exist. Because k-ω SST is fully turbulent, these cases test the trends with height and flap angle more than absolute accuracy. The single-element data show how large the transition effect can be near the downforce peak (C<sub>L</sub> 1.39 tripped vs 1.72 free), and the tolerances do **not** allow for it.
- **Gap discrepancy:** on the published coordinates, the gap by the text's definition is 0.026c, not the 0.032c stated in §8.2. The coordinates are used as published.

### 3.6 NACA 0012 wing (theory estimate) [6]

- **Lift:** 2D NACA 0012 section data from Abbott & von Doenhoff [6] at Re ≈ 10⁶, corrected to a rectangular AR = 6 wing with Prandtl lifting-line theory. The estimate C<sub>L</sub> ≈ 0.60–0.65 is sound for an AR = 6 wing below stall.
- **Drag:** the C<sub>D</sub> reference of 0.044 is probably high. Induced drag $C_L^2/(\pi \, AR \, e)$ ≈ 0.021 (e ≈ 0.95) plus fully-turbulent profile drag ≈ 0.012–0.014 gives about 0.030–0.035. A C<sub>D</sub> below 0.044 therefore does not by itself show under-prediction.

### 3.7 NACA 4412 in ground effect (regression check)

C<sub>L</sub> = 1.25 (accepted range 1.0–1.6) is an engineering estimate for an inverted NACA 4412 with endplates at h/c = 0.15. It has no published source. The case exists to exercise the moving-ground, wing + endplate meshing and per-part force paths.

### 3.8 DrivAer notchback: Hupertz et al. (2021) [13], AutoCFD5 case 2a

- **Model:** Ford's full-scale Open Cooling DrivAer, notchback, with the cooling inlets closed, a detailed underbody and static wheels on plinths (AutoCFD5 test case 2a). Measured in the Pininfarina open-jet wind tunnel at 140 km/h.
- **Reference:** C<sub>D</sub> = 0.255, C<sub>L</sub> = 0.087 (front −0.023, rear 0.111), lift positive upward, frontal area 2.17 m². Taken from Table 1 of Ashton et al. [14], which quotes [13]; [13] itself was not read. The same table gives their scale-resolving CFD at C<sub>D</sub> 0.274 (+7.5 %), a useful bound on what CFD of this car reaches.
- **Scoring:** only C<sub>D</sub> of the whole car (body + wheels + plinths), ±10 %. Lift is reported, not scored: RANS lift on this car is known to be poor (the SRS result above is 0.033 against 0.087). RapidFOAM reports downforce, so the measured lift corresponds to C<sub>L</sub> = −0.087.
- **Geometry:** not stored in this repository. `benchmarks/drivaer_notchback/prepare_geometry.py` downloads the workshop STL, checks its SHA-256, drops the workshop's own domain and control surfaces, and writes `drivaer_body.stl`, `drivaer_wheels.stl` and `drivaer_plinths.stl` (about 8.5 million triangles in total) into the benchmark folder.
- **Known differences, fixed before any run:** the floor splits at x = −2.339 m (`flow.ground_no_slip_start`: slip upstream, fixed no-slip downstream) to match the workshop's 55 mm floor boundary-layer start. The inlet uses ν<sub>t</sub>/ν = 10 instead of the workshop's 5 m length scale, and no open-jet correction is applied.

### 3.9 Windsor body: Varney et al. (2021) [15]

- **Model and facility:** the 25 % scale Windsor body (1.044 m long, 0.389 m wide, 50 mm ground clearance), square-back, without wheels, on four mounting pins, in the Loughborough Large Wind Tunnel: a closed 1.92 m × 1.32 m working section with a fixed floor. Measured at 39.67 m/s (Re<sub>L</sub> = 3.0 × 10⁶ at the recorded 277.7 K), 300 s mean.
- **Reference:** C<sub>D</sub> = 0.307, C<sub>L</sub> = −0.0296 (lift positive upward), frontal area 0.112 m², printed in the dataset's force file. The same set has 128 mean surface pressures (centreline, upper glasshouse, front bumper, base) and PIV planes, kept for later comparison.
- **Scoring:** C<sub>D</sub> of the whole model (body + pins), ±10 %. The pins carry the model to the balance below the floor, so their force is assumed to be part of the measurement (the dataset does not say so explicitly). Lift is reported as an absolute error, not scored: it is close to zero, so a percentage band would be meaningless.
- **Tunnel walls:** the data are **not corrected for blockage** (4.4 %), so the domain is the working section itself, taken from the dataset's tunnel geometry: half model, 0.96 m to the side wall, 1.32 m to the roof, slip side and top walls. The floor is no-slip from x = −2.5 m (the end of the contraction), slip upstream to the inlet at −4.0 m; the outlet at +6.0 m is a straight extension where the tunnel has its diffuser.
- **Assumptions fixed before any run:** inlet turbulence intensity 0.2 % (not stated in the dataset), ν<sub>t</sub>/ν = 10, the force basis above. The wake is known to switch between two asymmetric states [15]; a steady RANS solve on a half model cannot show this.
- **Geometry:** not stored in this repository (licence CC BY-NC 4.0). `benchmarks/windsor_squareback_nw/prepare_geometry.py` converts the dataset's binary STL (mm) to `windsor_nw_body.stl` and `windsor_nw_pins.stl` (ASCII, metres) after checking its SHA-256. The four mounting pins are the shells that reach below the body's underside; they have their own STL since 2026-12-14 (before, one `windsor_nw.stl` held both) so a refinement under the body can leave them out. The scored force is the total of both, as before.

### 3.10 Windsor body with wheels: Varney et al. (2021) [15]

- **Model and facility:** the same body and tunnel as §3.9, in the with-wheels configuration: open wheel arches and four stationary 150 mm wheels. Measured at 39.56 m/s (Re<sub>L</sub> = 3.03 × 10⁶ at the recorded 275.9 K), 300 s mean.
- **Reference:** C<sub>D</sub> = 0.389, C<sub>L</sub> = 0.1435 (lift positive upward), frontal area 0.118 m², from the dataset's with-wheels force file.
- **Scoring:** C<sub>D</sub> of the whole model (body + pins + wheels), ±10 %, set before any run. Lift is reported, not scored, as for the other bodies, so a search scores this case on drag like them.
- **Wheels:** taken to be weighed with the body. The dataset's with-wheels floor insert has a 25 mm pocket under each tyre (absent from the no-wheels floor), so the wheels hang on the model's axles and clear the floor. They are modelled as stationary walls (`rotating: false`, the floor is fixed) with RapidFOAM's contact plinth (1.5 mm) under each tyre; the floor pockets are not modelled.
- **Everything else** (half model, working-section domain, floor split, inlet turbulence) is as in §3.9.
- **Geometry:** not stored in this repository (licence CC BY-NC 4.0). `benchmarks/windsor_squareback_ww/prepare_geometry.py` checks the SHA-256 of the with-wheels assembly STL, splits it into the body and the two +y wheels and writes them in metres.

## 4. Numerical method

Every case is generated by the same pipeline as user cases (`build_case_from_dict`). Only the geometry, flow conditions and reference values differ. The settings below were read from the generated case files.

| Item | Setting |
| :--- | :--- |
| Solver | `simpleFoam` (steady, incompressible), SIMPLEC (`consistent true`), 2 non-orthogonal correctors; potential-flow initialisation |
| Turbulence model | k-ω SST [7, 8] (`kOmegaSST`, OpenFOAM v2606) |
| Convection | `bounded Gauss limitedLinear 1` for U, k, ω (second-order, TVD-limited) |
| Gradients | `cellLimited Gauss linear 1` for U, k, ω; `Gauss linear` otherwise |
| Laplacian / snGrad | `Gauss linear limited corrected 0.5` |
| Linear solvers | p: GAMG (DIC-Gauss-Seidel), tolerance 10⁻⁷, relTol 0.01; U, k, ω: PBiCGStab + DILU, tolerance 10⁻⁸, relTol 0.01 |
| Under-relaxation | U 0.7, k 0.5, ω 0.5; p 0.7 |
| Walls | `noSlip`; wall functions `nutUSpaldingWallFunction` [9], `kqRWallFunction`, `omegaWallFunction` |
| Inlet | uniform velocity; turbulence intensity 0.5 % (Ahmed), 0.2 % (Tyrrell and Zerihan, matching [4]; Windsor), 0.26 % (DrivAer); ν<sub>t</sub>/ν = 10 |
| Outlet | p = 0; `pressureInletOutletVelocity`, `inletOutlet` for k, ω |
| Ground | Ahmed: stationary `noSlip` floor (fixed ground board, as in [1, 2]). Wings: moving ground at free-stream speed (moving belt, as in [4]) |
| Side and top | `slip`. The wind-tunnel walls are **not** modelled |
| Symmetry | half model, mirrored about the centre plane x = 0. Forces are doubled |
| Fluid | ρ = 1.225 kg/m³; ν = 1.516 × 10⁻⁵ m²/s, except Ahmed 0° and 12.5° (ν = 1.46 × 10⁻⁵ m²/s at 60 m/s, to match the Reynolds number of [1]) |

**Mesh** (snappyHexMesh, `standard` fidelity):

| | Ahmed | Tyrrell 026 |
| :--- | :--- | :--- |
| Domain (half model, x × y × z) | 0.97 × 1.69 × 13.6 m; inlet 4.2 m (≈ 4 L) upstream of the nose, outlet 8.4 m (≈ 8 L) behind the base | 2.0 × 1.5 × 5.0 m (free air: 2.25 m tall, 1.5 m above the wing) |
| Background cell | 34.7 mm | 40 mm |
| Surface cells (level 4–5) | 2.2–1.1 mm | 2.5–1.25 mm |
| Refinement regions | distance-based shells around the body; near-wake (level 3) and far-wake (level 1) boxes | same |
| Prism layers | 8 layers, expansion 1.1, first layer 0.54 mm (target y⁺ ≈ 30), two-pass layering | wall-resolved: 26 layers, expansion 1.15, first layer 15 µm (mean y⁺ 1.5–2.0 on the wing), 3.7 mm stack, on wing, flap, endplates and (ground-effect cases) the moving ground; the double-element cases use the same settings. The layer pass relaxes only the determinant, volume and tet-quality checks (`minDeterminant` 10⁻⁶, `minVol` 10⁻²⁰, `minTetQuality` off), which otherwise reject the flat thin prisms; 16 h walltime |
| Cells | ≈ 6.1–6.2 × 10⁶ | 4.9–5.4 × 10⁶ in ground effect; 8.4 × 10⁶ in free air (taller domain) |
| Double-element wing | — | main element and flap refined one level finer (surface level 5–6, 0.63–1.25 mm; edges level 7) through `mesh_regions`, for the 1 mm thick flap and the 7.6–8.6 mm slot. Two full 3.7 mm stacks would nearly fill the slot, so snappyHexMesh's `maxThicknessToMedialRatio` 0.3 thins the layers there to about 1.1–1.3 mm |

The wall treatment uses Spalding's law of the wall [9], which is valid across the viscous sublayer, buffer layer and log layer, so the solution does not depend on y⁺ falling in a narrow band. Mesh quality is checked by `checkMesh` and reported in each `results.json` as `mesh_verdict`.

## 5. Evaluation procedure

### 5.1 Force averaging and convergence

Forces are taken from OpenFOAM `forces` function objects (total and per part) and averaged over the **last 200 iterations**. The convergence monitor, `rapidfoam.postproc.forces.check_convergence`, computes for drag and for downforce

$$\varepsilon = \max\left(\frac{\sigma_{200}}{|\bar F|},\ \frac{|\bar F_{\text{2nd half}} - \bar F_{\text{1st half}}|}{|\bar F|}\right)$$

over the same 200-iteration window. Here σ₂₀₀ is the standard deviation over the window and the second term is the change in the mean between its two halves. The downforce reference is floored at 0.25 × the drag, to avoid dividing by a near-zero lift. A run is **converged** when ε < 0.5 % for both forces. A run that reaches `endTime` first is reported as `completed` (not converged). It is still scored on the averaged forces, but such a pass is weaker evidence.

### 5.2 Scored force basis

Both Ahmed sources subtract the stilts' tare loads [1, 2]. The stilts are still meshed and solved, because they shape the underbody flow, but only the body force object is scored (`reference.force_parts: ["ahmed_body"]`). The total including stilts is reported as `cd_total`. If a listed part is missing from the output, the benchmark fails rather than silently falling back to the total. The wing cases score wing + endplates, matching the balance measurement in [4].

### 5.3 Tolerances

The error is $E = |S - D| / |D|$, with S the simulated and D the reference value. A case passes when every scored quantity satisfies E ≤ tolerance. The tolerances were set by us from two things:

- the scatter between independent measurements of the same case, where there is more than one (Ahmed 25°: 0.285 [1] vs 0.299 [2], 4.8 %; 35°: 0.258 vs 0.279, 7.8 %);
- the stated repeatability of the measurement (Tyrrell C<sub>D</sub>, [§3.4](#34-tyrrell-026-wing-in-ground-effect-zerihan-2001-4-zerihan--zhang-2000-5)).

They are not taken from the sources, and they are not derived from a quantified numerical uncertainty.

## 6. Results

| Case | Status | C<sub>D</sub> sim | C<sub>D</sub> ref | E<sub>D</sub> | C<sub>L</sub> sim | C<sub>L</sub> ref | E<sub>L</sub> | Converged | Mesh | Result |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `ahmed_0deg` | recorded (60 m/s) | 0.268 | 0.250 | 7.3 % | — | — | — | no | Bad | PASS |
| `ahmed_12_5deg` | recorded (60 m/s) | 0.252 | 0.230 | 9.6 % | — | — | — | no | Bad | PASS |
| `ahmed_25deg` | recorded | 0.296 | 0.299 | 0.9 % | — | — | — | yes | Bad | PASS |
| `ahmed_35deg` | recorded | 0.282 | 0.279 | 1.0 % | — | — | — | no | Bad | PASS |
| `tyrrell026_ground_h0448` | recorded (15 µm first layer) | 0.0463 | 0.037 | 25.0 % | 0.812 | 0.91 | 10.8 % | yes | Bad | **FAIL** (C<sub>L</sub>, C<sub>D</sub>) |
| `tyrrell026_ground_h0224` | recorded (15 µm first layer) | 0.0556 | 0.047 | 18.3 % | 1.072 | 1.19 | 9.9 % | yes | Bad | PASS |
| `tyrrell026_ground_h0112` | recorded (15 µm first layer) | 0.0684 | 0.066 | 3.6 % | 1.240 | 1.39 | 10.8 % | yes | Bad | **FAIL** (C<sub>L</sub>) |
| `tyrrell026_freestream` | recorded (15 µm first layer) | 0.0442 | 0.0285 | 55.3 % | 0.617 | 0.69 | 10.6 % | yes | Bad | **FAIL** (C<sub>L</sub>, C<sub>D</sub>) |
| `zerihan_double_datum_h0395` | recorded (15 µm first layer, free trans.) | 0.2388 | 0.198 | 20.6 % | 1.929 | 2.12 | 9.0 % | yes | Bad | **FAIL** (C<sub>D</sub>) |
| `zerihan_double_datum_h0158` | recorded (15 µm first layer, free trans.) | 0.2818 | 0.253 | 11.4 % | 2.460 | 2.80 | 12.2 % | yes | Bad | **FAIL** (C<sub>L</sub>) |
| `zerihan_double_low_h0395` | recorded (15 µm first layer, free trans.) | 0.1336 | 0.102 | 31.0 % | 1.396 | 1.46 | 4.4 % | yes | Bad | **FAIL** (C<sub>D</sub>) |
| `drivaer_notchback` | recorded (`standard`, split floor) | 0.2775 | 0.255 | 8.8 % | −0.074 *(lift +0.074)* | — *(+0.087)* | — | no | Bad | **FAIL** (`usable=False`) |
| `naca0012_wing_a8` | recorded | 0.0395 | 0.044 | 10.2 % | 0.579 | 0.625 | 7.4 % | yes | Marginal | PASS (theory estimate) |
| `naca4412_ground_h015` | recorded | 0.0661 | — | — | 1.019 | 1.25 | 18.5 % | yes | Bad | PASS (regression only) |

**Tyrrell 026 (wall-resolved mesh).** The four cases were generated at commit `8cedbc8` and scored at `5f0da0e` (mesh and geometry are the same at both). All converged: the ground-effect cases in 456–598 iterations (1.4–1.9 h on 16 cores, 4.9–5.4 × 10⁶ cells), free air in 479 iterations (3.9 h on the older node, 8.4 × 10⁶ cells). Mean y⁺ on the wing is 1.5–2.0 (maximum 58–98 where the layer stack thins). The meshes are rated *Bad* because of the decomposition-tet faces described in limitation 8. One of the four is within tolerance, h/c 0.224, and only just (C<sub>L</sub> −9.9 % against ±10 %).

| Case | C<sub>L</sub> sim ÷ measured | C<sub>L</sub> ÷ free-air C<sub>L</sub>, sim | C<sub>L</sub> ÷ free-air C<sub>L</sub>, measured |
| :--- | :---: | :---: | :---: |
| free air | 0.894 | 1 | 1 |
| h/c 0.448 | 0.892 | 1.315 | 1.319 |
| h/c 0.224 | 0.901 | 1.737 | 1.725 |
| h/c 0.112 | 0.892 | 2.009 | 2.014 |

The ground effect itself is reproduced: relative to free air, the simulated lift rises with proximity within 0.8 % of the measured ratios at all three heights. The error is a uniform shortfall of 9.9–10.8 % in lift, present in free air as well, so it does not come from the ground-effect physics. Checked and ruled out: the profile matches all 88 points of Table 2 of [4]; its chord line is at 3.454° and the thesis's inclinometer line (trailing edge resting on the pressure surface) at 0.996°, i.e. the 1° reference incidence (3.45° true); the generated heights are exact; span (1100 mm), chord (223.4 mm), endplates (250 × 100 × 4 mm) and the coefficient definitions match §2.2.1 and the nomenclature of [4]. Remaining candidates are the turbulence model, the unmodelled tunnel walls (closed 2.1 × 1.7 m test section; we found no wall correction in [4]), the assumed endplate placement and the read-off of the reference values. The thesis's own 2D CFD of this wing (Chapter 9 of [4]) found that the turbulence model alone changed the result by more than this offset (Spalart–Allmaras: correct trend, C<sub>l</sub> about 15 % high; k-ω: too little suction near the ground). Drag is 4–25 % high in ground effect and 55 % high in free air, where the measured value is doubtful (see below). At h/c 0.224 lift was still rising slowly when the run met the stopping rule (about 1.072 to 1.081 over the last 60 iterations), so its error may be slightly smaller than recorded. The tolerances are unchanged.

The first Tyrrell runs, on the wall-function mesh (8 layers, mean y⁺ ≈ 26), are kept below for comparison; they are no longer scored.

**Zerihan double-element wing (wall-resolved mesh).** The three cases were generated at commit `45611a1` on the same 26-layer, 15 µm first-layer + ground-layer recipe as the single-element Tyrrell runs (18.7–20.4 × 10⁶ cells on 16 cores; restarted cleanly from iteration 500 with a 48 h walltime so all three reached convergence in 777–1156 iterations) and scored at `4932fed`. Mean y⁺ is 1.3–3.4 on the main wing and 1.4–7.1 on the flap. All three are `usable=True` and all three fail overall by missing one of the two bands: `datum_h0395` passes C<sub>L</sub> (−9.0 %) and misses C<sub>D</sub> by 0.6 % (+20.6 % vs ±20 %); `datum_h0158` passes C<sub>D</sub> (+11.4 %) and misses C<sub>L</sub> (−12.2 % vs ±10 %); `low_h0395` passes C<sub>L</sub> (−4.4 %) and misses C<sub>D</sub> (+31.0 %). Remember all double-element measurements were free-transition (§3.5), while k-ω SST is fully turbulent. The trends are captured: reducing ground height from h/c 0.395 to 0.158 raises C<sub>L</sub> by 1.275× against 1.321× measured (within 3.5 %), and increasing flap angle from −8.5° to datum raises C<sub>L</sub> by 1.382× against 1.452× measured (within 4.8 %).

**DrivAer notchback (`standard` preset, split floor at x = −2.339 m).** Generated and scored at commit `4932fed` (32 cores × 8 GB on `cpu-sr850-01`, 21.8 × 10⁶ cells, 15.1 h walltime; `topoSet` + `createPatch` split 3,286 upstream ground faces into `ground_upstream`, leaving 22,805 faces on `ground`). Whole-car C<sub>D</sub> = 0.2775 is +8.81 % above the Pininfarina measurement (0.255, within the ±10 % band) and close to Ashton et al.'s scale-resolving CFD (0.274, +7.5 % [14]). Unscored upward lift is +0.0736 against +0.087 measured (RapidFOAM `cl_sim = -0.0736`). At `endTime = 2500`, drag had settled (±0.35 % over the last 200 iterations) while lift still oscillated (±7.47 %), so status is `completed` (unconverged). Mean y⁺ is 20.3 on the body, 18.0 on the wheels and 16.0 on the plinths (81 % of wetted faces carry a prism layer). The automated benchmark result is **FAIL (`usable=False`)** because of two checks: `max_skewness = 15.95` (> 6) and 5,628 self-intersections in the workshop STL (`surface.ok = False`). When first scored, a third check also failed: `drivaer_body`, `drivaer_wheels` and `drivaer_plinths` were each reported as an open (leaking) patch. That was a false alarm: each part is open only where it meets another part or the ground, while the car as a whole is closed. The mesh check now recognises touching parts from checkMesh's bounding boxes and reports them as a warning; an open patch that touches nothing is still fatal. Re-scoring this run with the corrected check changes nothing else (C<sub>D</sub> +8.81 %, still `usable=False`). The skewness is real. The prism layers are thin: although 81 % of faces carry at least one layer (body 87 %, wheels 69 %, plinths 30 %), the mean layer count is 3.9 of 8 on the body, 1.6 of 8 on the wheels and 0.7 of 8 on the plinths, which is why mean y⁺ (16–20) is below the y⁺ 30 target.

**Tyrrell 026 in ground effect (wall-function mesh, superseded).** The three runs were generated at commit `2975794` and scored at `786f97c` (the `git_sha` in `results.json`); the geometry is the same at both. All three converged in 600–810 iterations (about 1–1.5 h on 16 cores, ≈ 3.0–3.3 × 10⁶ cells, mesh *Marginal*, 86–92 % prism-layer coverage on the wing). Lift is under-predicted, and the shortfall grows toward the ground (−9 %, −6 %, −21 %); drag is over-predicted at the two upper heights (+30 %, +25 %). The measured downforce keeps rising from h/c 0.224 to its peak at 0.112 (1.19 → 1.39). The simulation's does not (1.115 → 1.097), and the wing's own pressure drag grows over that step while its friction drag stays flat, which points to a loss of suction on the underside rather than a friction or endplate effect. The causes are being investigated with diagnostic runs that are not part of the suite: surface pressures compared with the thesis's Fig. 22b, a refined wing–ground gap, and prism layers on the ground.

**Tyrrell 026 in free air (wall-function mesh, superseded).** Converged in 537 iterations (≈ 6.7 × 10⁶ cells, mesh *Marginal*; prism layers reach 82 % of the target thickness on the wing and 51 % on the endplates). Lift is 12.7 % low and drag 56 % high, so the shortfall is already present far from the ground. Relative to each run's own free-air lift, the simulated ground effect matches the measured one at h/c 0.448 (1.37 vs 1.32) and 0.224 (1.85 vs 1.72); only at h/c 0.112 does the simulation miss the final rise (1.82 vs 2.01). Most of the ground-effect lift error is therefore a baseline offset, not a ground-effect error. The measured C<sub>D</sub> of 0.0285 is low for a wing of aspect ratio 4.9 at C<sub>L</sub> 0.69, whose induced drag alone is of the order of 0.02–0.03, and the thesis reports the transition-fixed drag readings as not very repeatable (§6.3). The drag reading will be re-checked against Fig. 20b.

**Diagnosis so far (not part of the suite).** Copies of the h/c 0.224 and 0.112 cases were re-run with surface sampling. At h/c 0.224 the mid-span pressure distribution agrees with Fig. 22b of [4] (suction peak −2.43 vs −2.53 at x/c ≈ 0.18; reversed flow only over the last 10 % of chord). At h/c 0.112 the suction is about 0.3–0.4 C<sub>p</sub> too weak from x/c 0.1 to 0.5, and the underside flow is reversed from x/c ≈ 0.72. Refining the wing–ground gap fourfold (12.8 × 10⁶ cells) changed C<sub>L</sub> by −0.9 %; five prism layers on the ground raised it by 6.8 % but left the separation in place. The leading hypothesis was that wall functions on the wing (mean y⁺ ≈ 26, maximum ≈ 226) predict the trailing-edge separation too early.

**Wall-resolved mesh (diagnostic runs).** With the default quality gate, a 15 µm first layer was dropped on most of the wing and all of the ground: snappyHexMesh's determinant check (10⁻³) rejects flat thin prisms. Relaxing that check, and the volume and tet-quality checks, in the layer pass only (mesh-only tests at h/c 0.112) put layers on 92 % of the boundary faces (wing 23.9 of 26 layers on average, ground 16.5, endplates 13.1; 5.2 × 10⁶ cells); a 40 µm first layer gave 94.5 %. The full solves on the 15 µm mesh were stable and gave:

| h/c | C<sub>L</sub> | vs [4] | C<sub>D</sub> | vs [4] |
| :--- | :---: | :---: | :---: | :---: |
| 0.224 | 1.072 | −9.9 % | 0.0556 | +18 % |
| 0.112 | 1.240 | −10.8 % | 0.0684 | +3.6 % |

The rise in downforce from h/c 0.224 to 0.112 is now 1.157 against the measured 1.168, so the ground-effect trend is reproduced; on the wall-function mesh downforce fell over that step. The underside flow still reverses from x/c ≈ 0.74 at h/c 0.112, and the trailing-edge pressures there agree with Fig. 22b, so this separation is probably real. A roughly uniform lift shortfall of about 10 % remains at both heights, similar to the 12.7 % in free air on the old mesh; possible causes not yet tested are the unmodelled tunnel walls, the endplate geometry and the read-off of the reference values. On this evidence the four Tyrrell benchmarks were moved to the wall-resolved mesh; the tolerances are unchanged.

**Ahmed 25°.** The re-run with the corrected stilt position converged in 1765 iterations and gives body-only C<sub>D</sub> = 0.296 (total model with stilts 0.323), within 0.9 % of Meile et al. [2]. The old geometry gave 0.297, so the stilt position has a negligible effect at this slant.

**Ahmed 0°, 12.5° and 35° (corrected geometry).** All three reached their iteration caps (2500, 2500 and 4500) without meeting the stopping rule; they are recorded as `completed`, not converged. Over the last 200 iterations body drag was steady (ε 0.09–0.12 %) but downforce was not (ε 3.1 % at 0°, 4.2 % at 12.5°, 1.1 % at 35°). The 200-iteration mean of body drag was still falling slowly, by 1.1–1.5 % over the last 1000 iterations and 0.03–0.2 % over the last 200, which moves C<sub>D</sub> toward the reference; it does not change any result. The 0° and 12.5° cases were generated at commit `6c8ffd4` (60 m/s, ν = 1.46 × 10⁻⁵ m²/s) and 35° at `6ecf5a3`; all three were scored at `2c66a80`.

| Case | Body C<sub>D</sub> | Reference | Error | Tolerance | Total model with stilts | Earlier value |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| 0°, 60 m/s | 0.268 | 0.250 [1] | +7.3 % | ±12 % | 0.292 | 0.273 at 40 m/s (+9.1 %, not scored) |
| 12.5°, 60 m/s | 0.252 | 0.230 [1] | +9.6 % | ±12 % | 0.276 | 0.258 at 40 m/s (+12.3 %, recorded FAIL until now) |
| 35° | 0.282 | 0.279 [2] | +1.0 % | ±10 % | 0.308 | (0.288, old stilt position) |

At 60 m/s drag fell by 2 % at 0° and 12.5° relative to 40 m/s, the direction expected from the higher Reynolds number. The 12.5° case therefore moves from a narrow fail to a pass. The change of speed was made because the reference was measured at 60 m/s, before the 60 m/s result was known, and the 40 m/s result is kept in this report. The tolerance is unchanged.

The value in brackets comes from the old Ahmed geometry (rear stilts misplaced); it is shown only for transparency and is not scored. The NACA cases were run on 2026-12-02/03 at commit `31450a0` (16 cores, 16 h walltime). Raw output for each case is in `<case>/results.json`, and the force histories are in `<case>/convergence.png`.

In the old Ahmed runs that did not converge, drag had settled (under 0.1 % change over the last 200 iterations at 0° and 12.5°, 0.5 % at 35°). Downforce had not: it swung by about ±2 % at 0° and 12.5°, and by about ±8 % with a 12 % drift at 35°. Their meshes were rated *Bad* for local defects: partial prism layers on the stilts, a few near-zero-determinant cells, and maximum non-orthogonality 66.7°.

![RapidFOAM OpenFOAM v2606 validation summary: Ahmed drag by slant angle, Tyrrell 026 and Zerihan two-element wing downforce against ground height, wing drag, the DrivAer full car and the NACA checks](validation_summary.png)

*Drawn only from each benchmark's recorded `results.json` and `reference.json` (`plot_benchmarks.py`, [§8](#8-reproducing-a-benchmark)); the force histories feed the per-case convergence plots, not this chart. Errors are signed: negative means below the reference.*

## 7. Limitations and open issues

1. **No grid-convergence study yet.** Each case is run on one mesh, so the discretisation uncertainty is not quantified and the differences in §6 cannot be split into modelling error and numerical error. RapidFOAM already supports a three-mesh study (`setup_case.py … --grid-refine`, then `read_forces.py --grid`, which reports Richardson extrapolation and the GCI [10, 11]). Running it on at least one Ahmed and one Tyrrell case is the next step.
2. **Steady RANS of unsteady wakes.** The Ahmed wake at 25°–35° is unsteady, and the 25° slant flow is close to the drag crisis at about 30° [1]. Steady k-ω SST gives a time-averaged answer at best. Oscillating forces at `endTime` (§6) are a symptom of this.
3. **Fully turbulent boundary layers.** k-ω SST has no transition model. The single-element Tyrrell cases are therefore compared with the tripped data. The double-element data were measured with free transition only, so laminar regions in the test are a known source of difference there (§3.5). The NACA 0012 estimate and the 4412 check do not account for laminar flow.
4. **Wind-tunnel walls and supports are not modelled.** Blockage was 3.8 % in [2]. The Tyrrell support struts and the tunnel walls are omitted, and the CFD domain is wider than the 2.1 m tunnel. The thesis does not say whether the moving belt ran during the free-air tests. The free-air case keeps it moving, which matters little at h/c = 3.36.
5. **Ahmed 0° and 12.5° and the reference speed.** Until 2026-12-04 these two ran at 40 m/s (Re<sub>L</sub> = 2.75 × 10⁶) although their only reference [1] was measured at 60 m/s (4.29 × 10⁶). They now run at the reference's Reynolds number. At 25°, [2] reports about 13 % change in C<sub>D</sub> over a fourfold range of Re, so the change of speed is expected to move C<sub>D</sub> by a few per cent at most.
6. **Values read off figures.** Ahmed 25°/35° from [1] and all Tyrrell points from [4] were read from plots. The estimated read-off error is given in each `reference.json`.
7. **Geometric assumptions.** The endplates' exact placement (single and double element) is not given in [4]. We set its lower edge 2 mm below the wing's lowest point, with the chord centred on the endplate. The Ahmed stilts follow Fig. 1 of [1, 2]. The double-element gap from the published coordinates (0.026c) differs from the gap stated in the text (0.032c).
8. **Mesh quality.** Thirteen of the fourteen recorded meshes were rated *Bad* for local defects. The influence of these defects on the forces has not been isolated. The wall-resolved Tyrrell mesh switches off snappyHexMesh's tet-quality check in the layer pass, which leaves about 4000 faces with poor decomposition tets (h/c 0.112: 4020 faces in 5.2 × 10⁶ cells). A mesh-only test with the check kept (`minTetQuality` 10⁻³⁰) had none, but fewer layers (wing 20.9 instead of 23.9 of 26 on average, endplates 10.6 instead of 13.1). The benchmarks keep the mesh the diagnostic solves were run on; the finite-volume solution does not use the tet decomposition. These runs were generated before the `fine` preset's aspect-ratio band (see the main README), so their mesh rating uses the default band (caution 100) against a maximum aspect ratio of about 430.

## 8. Reproducing a benchmark

STLs are generated analytically in pure Python as watertight meshes and passed to RapidFOAM's `build_case_from_dict()`. CI (`tests/test_benchmarks.py`) checks:

- STL watertightness and the stilt positions;
- the `reference.json` schema;
- full case generation;
- the scoring logic.

The 3D solves themselves run on HPC.

```bash
python benchmarks/run_benchmark.py list                                   # list cases
python benchmarks/run_benchmark.py generate ahmed_35deg                   # standard fidelity, 16 cores
python benchmarks/run_benchmark.py generate ahmed_35deg --fidelity fast --n-procs 8   # quick test
cd cases/bench_ahmed_35deg && sbatch run.sh                               # or ./Allrun.parallel
python benchmarks/run_benchmark.py evaluate ahmed_35deg cases/bench_ahmed_35deg --record
python benchmarks/plot_benchmarks.py --cases-root cases                   # redraw plots (needs matplotlib)
```

`plot_benchmarks.py` reads only `case_config.json` and `postProcessing/forces*/` from each case, so copying those files from the cluster is enough. It finds each case by the folder name recorded as `case_dir` in the benchmark's `results.json` (for example `bench_ahmed_0deg_60ms`), under `--cases-root`. It draws C<sub>D</sub> on the scored basis, with the Ahmed total shown for comparison. Machine-readable citations are in [`references.bib`](references.bib).

## 9. Sensitivity studies

These test how well the shipped presets work across geometries and how much results depend on mesh size and individual default settings. Each study starts from one benchmark and changes only the keys listed under `overrides` (`null` deletes a benchmark-specific override so the shipped preset applies). The question, thresholds and decision rule are written into each study file **before** any variant is run (`benchmarks/sensitivity/*.json`) and are not changed afterwards.

The studies follow a three-stage plan:

1. **Stage 1 (`kind: "presets"`):** run the shipped presets (`fast`, `standard`, `fine`) with **no** benchmark-specific `layers`, `mesh_quality`, cell-size or iteration overrides across four geometries (Ahmed 25°, Tyrrell 026 at h/c 0.112, Tyrrell 026 free air, DrivAer notchback). Each preset is scored against the benchmark's own fixed tolerance alongside cell count and wall-clock hours.
2. **Stage 2 (`kind: "variants"`):** test targeted candidate default changes only where Stage 1 shows a problem; any candidate proposed as a new default must then be checked across **all four** Stage 1 benchmarks (a default must help overall, not on one case). Candidates that change the mesh are screened first (`kind: "mesh"`): each is meshed next to an unchanged control from the same Stage 1 preset and the solve stops after one iteration, so only candidates that clearly improve the mesh go on to full solves.
3. **Stage 3 (`kind: "grid"`):** run three-mesh grid-independence ladders (observed order and GCI) on the chosen settings.

| Stage | Study | Benchmark | Variants | Question | Threshold (fixed in advance) |
| :---: | :--- | :--- | :--- | :--- | :--- |
| 1 | `presets_ahmed_25deg` | Ahmed 25° | `fast` / `standard` / `fine` as shipped | which preset passes and at what cost | benchmark tolerance: body C<sub>D</sub> ±15 % |
| 1 | `presets_tyrrell026_ground_h0112` | Tyrrell, h/c 0.112 | `fast` / `standard` / `fine` as shipped | which preset passes and at what cost | benchmark tolerance: C<sub>L</sub> ±10 %, C<sub>D</sub> ±20 % |
| 1 | `presets_tyrrell026_freestream` | Tyrrell, free air | `fast` / `standard` / `fine` as shipped | which preset passes and at what cost | benchmark tolerance: C<sub>L</sub> ±10 %, C<sub>D</sub> ±20 % |
| 1 | `presets_drivaer_notchback` | DrivAer notchback | `fast` / `standard` / `fine` as shipped | which preset passes and at what cost | benchmark tolerance: whole-car C<sub>D</sub> ±10 % |
| 2 | `layers_tyrrell026_h0112` | Tyrrell, h/c 0.112 | `fine` preset as shipped; `fine`'s 20-layer stack only; ground layers off only | is `fine` good enough near the ground, and which difference matters | C<sub>L</sub> within 2 %, C<sub>D</sub> within 5 % of the recorded run |
| 2 | `defaults_ahmed_25deg` | Ahmed 25° | y⁺ target 45 (`y_plus_fit`); `linearUpwind` for U; 8 layers on the floor | do these `standard` defaults move the drag | body C<sub>D</sub> within 2 % |
| 2 | `screen_ahmed_25deg`, `screen_tyrrell026_ground_h0112`, `screen_tyrrell026_freestream`, `screen_drivaer_notchback` | all four | per preset (`fast`, `standard`): control; layering gate `minTetQuality` −1e30; layering gate `maxNonOrtho` 70; `maxThicknessToMedialRatio` 0.5 (mesh only) | does one layer default give more prism layers without hurting the mesh | vs its control: stack fraction +10 points or first-layer coverage +5 points; no new fatal issue, no cap, verdict no worse, cells ≤ +25 %. Goes to full solves if no harm on any of 8 pairs and PASS on ≥ 4 pairs with room to gain (control stack fraction < 0.90) |
| 2 | `screen_drivaer_contact` | DrivAer notchback | `fast`: control; level-7 box (1.8 mm cells, 12.6 mm tall) over each tyre footprint; level-8 box (0.9 mm, 5 mm tall) (mesh only) | does refinement at the tyre contacts remove the extreme skewness | worst face skewness ≤ 6; no new fatal issue, no cap, verdict no worse, cells ≤ +60 % |
| 2 | `wing_tyrrell026_ground_h0112`, `wing_tyrrell026_freestream` | Tyrrell, h/c 0.112 and free air | per preset, against a control of the same preset: `linearUpwind` for U; ground layers (5 / 8); on `standard` also y⁺ 27 with `y_plus_fit` and `fine`'s y⁺ 1 stack | which single change reduces the wing lift error | vs the control: \|C<sub>L</sub> error\| down ≥ 3 points, \|C<sub>D</sub> error\| up ≤ 3 points, both runs usable; a proposed default must pass on both Tyrrell cases, then be checked on Ahmed and DrivAer |
| 2 | `confirm_tyrrell026_ground_h0224`, `confirm_tyrrell026_ground_h0448`, `confirm_ahmed_25deg`, `confirm_drivaer_notchback` | Tyrrell h/c 0.224 and 0.448 (targets), Ahmed 25° and DrivAer (checks) | `standard` as shipped (control); `standard` + `linearUpwind` for U | does `linearUpwind` improve accuracy, lift and drag weighed together, on cases not used to choose it | targets: ⅔ ΔC<sub>L</sub> + ⅓ ΔC<sub>D</sub> ≤ −3 points, neither \|error\| up > 5 points, both runs usable and converged, cells ≤ +25 %; checks: \|C<sub>D</sub> error\| up ≤ 3 points, cells ≤ +25 %, no new usability problem; DrivAer only after the other three PASS; default only if all four PASS |
| 2 | `tet_ahmed_25deg`, `tet_tyrrell026_ground_h0112`, `tet_tyrrell026_freestream`, `tet_drivaer_notchback` | all four | per preset (`fast`, `standard`), against a control of the same preset: layering gate `minTetQuality` −1e30 | do forces and convergence stay as good when the layers are built | per run: no scored \|error\| up > 3 points, status no worse than the control, usable whenever the control is; face-tet counts and cells reported, not judged; DrivAer `standard` only after all other runs PASS; default only if every run PASSES |
| 2 | `endplate_tyrrell026_h0112` | Tyrrell, h/c 0.112 (wall-resolved) | control; `minMedialAxisAngle` 130; `nMedialAxisIter` 3; `nSmoothThickness` 5; `featureAngle` 80; endplate surface level 6; endplate-only 20-layer stack (mesh only) | which setting gives the endplate in-band first cells without costing the wing | endplate in-band +10 points or +4 layers; wing in-band down at most 2 points; cells ≤ 1.25 × |
| 2 | `global_*` (7 studies) | Ahmed 25°, Tyrrell h/c 0.112 and free air, DrivAer, Zerihan h0158 (`fast`); Tyrrell free air and Zerihan h0158 (wall-resolved) | control; `minMedialAxisAngle` 130; `nSmoothThickness` 5; both (mesh only) | does a global layer setting help every geometry, not only the endplate | per part: in-band down at most 2 points; gain +5 points over all parts or +10 on any part; across pairs: no harm anywhere, PASS on at least half of the pairs with room |
| 3 | `grid_ahmed_25deg` | Ahmed 25° | coarse / medium / fine, `cells_per_length` 20 / 30 / 45 (ratio 1.5) | discretisation error of the standard mesh | GCI on C<sub>D</sub> ≤ 3 %, monotonic |
| 3 | `grid_tyrrell026_h0112` | Tyrrell, h/c 0.112 | coarse / fine background cell 0.06 / 0.0267 m around the recorded 0.04 m (ratio 1.5) | discretisation error of the wall-resolved mesh | GCI ≤ 3 % on C<sub>L</sub>, ≤ 5 % on C<sub>D</sub> |

### Stage 1 results so far

Scored with `sensitivity.py evaluate` against each benchmark's fixed tolerance. "Recorded" is the benchmark's own recorded run (§6), shown for comparison. DrivAer `fine` is deliberately not run in stage 1, and the Ahmed and Tyrrell free-air `fine` runs did not finish (see the notes under the table).

| Benchmark | Preset | Cells | Hours | C<sub>D</sub> error | C<sub>L</sub> error | Status | Verdict |
| :--- | :--- | ---: | ---: | :---: | :---: | :--- | :--- |
| Ahmed 25° (C<sub>D</sub> ±15 %) | `fast` | 0.56 M | 0.27 | +7.7 % | — | completed | PASS |
| | `standard` | — | — | — | — | not run as a plain preset | — |
| | recorded (`standard` + benchmark mesh settings) | 6.14 M | 4.49 | −0.9 % | — | converged | PASS |
| | `fine` | 85.5 M | 23.4 (972 of 2500 iterations) | — | — | stopped early, fields lost | not scored (see note) |
| Tyrrell h/c 0.112 (C<sub>L</sub> ±10 %, C<sub>D</sub> ±20 %) | `fast` | 0.34 M | 0.05 | +25.2 % | −13.3 % | converged | FAIL (C<sub>D</sub>, C<sub>L</sub>) |
| | `standard` | 3.52 M | 0.99 | +8.7 % | −22.8 % | converged | FAIL (C<sub>L</sub>) |
| | `fine` | 40.1 M | 10.9 | −2.4 % | −14.3 % | converged, mesh truncated | FAIL (mesh truncated, C<sub>L</sub>) |
| | recorded (15 µm first-layer stack) | 5.19 M | 1.88 | +3.6 % | −10.8 % | converged | FAIL (C<sub>L</sub>) |
| Tyrrell free air (same bands) | `fast` | 0.61 M | 0.07 | +85.4 % | −16.2 % | converged | FAIL (C<sub>D</sub>, C<sub>L</sub>) |
| | `standard` | 8.36 M | 2.07 | +56.2 % | −12.3 % | converged | FAIL (C<sub>D</sub>, C<sub>L</sub>) |
| | `fine` | — | — | — | — | out of memory in layering (128 GB) | not run (see note) |
| | recorded (15 µm first-layer stack) | 8.44 M | 3.78 | +55.3 % | −10.6 % | converged | FAIL (C<sub>D</sub>, C<sub>L</sub>) |
| DrivAer (C<sub>D</sub> ±10 %) | `fast` | 2.36 M | 0.79 | +13.5 % | lift +0.073 (meas. +0.087) | completed, not usable | FAIL (C<sub>D</sub>, mesh) |
| | `standard` (= recorded) | 21.8 M | 14.9 | +8.8 % | lift +0.074 | completed, not usable | FAIL (mesh) |
| | `fine` | — | — | — | — | not run (see note) | — |

**Why DrivAer `fine` is not run (decided 2026-12-06, before any `fine` result was known).** The `standard` run is already inside the drag band, and what makes it unusable would not be cured by a finer mesh: the workshop STL's 5,628 self-intersections do not depend on the preset (the per-part open-patch flag, the other early blocker, was a false alarm and has been fixed in the check). A `fine` run would need several times the cells of `standard` (21.8 M cells, 15 h on 32 cores) and a large-memory node, for a result that would still be marked not usable. Whether `fine` fixes wing lift is answered by the cheaper Tyrrell `fine` runs. The effort goes instead into the usability checks on `standard` and into prism-layer coverage on complex geometry (stage 2). If `fine` is later proposed for full cars, a mesh-only `fine` run (snappyHexMesh, no solve) will check its cell count and layer coverage first.

**Why the other two `fine` runs have no result (2026-12-07).** Ahmed `fine` built 85.5 M cells and ran at about 75 s per iteration on 32 cores, so 2500 iterations could not fit its 24 h limit. It was stopped cleanly (`stopAt writeNow`) at iteration 972 just before the limit; because the preset uses `solver.reconstruct = none`, the job then deleted all fields, so it cannot be restarted. Only its force history survives, and it was still moving (C<sub>D</sub> ±3.8 % over the averaging window), so it is not scored. Tyrrell free-air `fine` ran out of memory in the snappyHexMesh layering pass on 32 cores × 4 GB. Neither is being rerun for now: the team uses `fast` and `standard`, and the Tyrrell h/c 0.112 `fine` result already answers whether y⁺ ≈ 1 fixes wing lift. `fine` stays a shipped preset but is not validated.

**All three `fine` meshes hit the cell cap (found 2026-12-07, after the results above were recorded).** The `fine` preset sets `maxGlobalCells` to 32 M. In every `fine` log snappyHexMesh reports that it reached this limit and stopped marking cells, partway through the distance-shell refinement, yet the meshes still grew to or past it (snapped meshes before layers: 32.2 M on Tyrrell h/c 0.112, 64.1 M on Ahmed, 105.1 M on Tyrrell free air). So no `fine` run built the mesh the preset describes, and the Tyrrell h/c 0.112 `fine` row is not a valid `fine` result: its surface refinement and its 20-layer stack were complete, but its refinement shells were not. Since this was found, `evaluate` marks any run whose snappyHexMesh log shows the limit as not usable ("mesh truncated"), so it cannot pass. That row was re-scored with the check; no other recorded run in this file hit the limit (checked in the logs of every recorded case still on disk; the two NACA cases' logs are gone, but at 2.3 M and 2.9 M cells they are far below any preset's cap).

What it shows so far:

- **Car-type bodies:** `fast` is already inside the band on Ahmed and 13.5 % high on DrivAer; `standard` brings DrivAer inside ±10 %. On DrivAer both meshes fail the usability check (skewness, thin prism layers: on `standard` only 3.9 of 8 layers survive on the body and 1.6 of 8 on the wheels). Layer growth on complex geometry is the clearest Stage 2 candidate.
- **Wing in ground effect:** `standard` loses lift near the ground (−22.8 %; it reproduces a 1.77× rise from free air to h/c 0.112 against 2.01× measured), so the shipped wall-function presets are not enough for a wing close to the ground. The `fine` run (truncated mesh, see above) gives only an indication: with 19.7 of 20 layers on the wing and mean wing y⁺ 1.7 it brings C<sub>D</sub> to −2.4 %, but C<sub>L</sub> stays at −14.3 %, below even the recorded wall-resolved run (−10.8 %). Lift does not improve steadily with resolution (`fast` −13.3 %, `standard` −22.8 %, `fine` −14.3 %), which suggests the lift shortfall comes mainly from something other than the wing mesh: the turbulence model, the ground (no ground layers; mean ground y⁺ 24 on `fine`) or the setup. Stage 2 should test those rather than more cells.
- **Wing in free air:** drag is +55 % or more at every mesh, including the wall-resolved recorded run, so it does not improve with resolution. That points to the model (fully turbulent k-ω SST against a tripped wing) or the reference drag, not to the presets.

### Stage 2 plan: boundary-layer screen (written 2026-12-07, before any screen run)

Stage 1 shows thin prism layers wherever the geometry is complex: on DrivAer `standard` 3.9 of 8 layers survive on the body, 1.6 of 8 on the wheels and 0.7 on the plinths (`fast`: 1.8 / 0.7 / 0 of 5), and the Tyrrell endplates keep 42–52 % of the stack. Ahmed keeps 96 %. The snappyHexMesh layering logs give the reasons. On DrivAer `standard` the layering gate's tet-quality rule (`minTetQuality` 1e-15) rejects 376,962 faces, non-orthogonality above 65° rejects 10,685, and the medial-axis rule thins the stack at 523,821 points; in the end only 39 % of the layer cells are added. On Tyrrell `standard` non-orthogonality is the main reason (3,824 faces) ahead of tet quality (1,051). The recorded Tyrrell runs already use `minTetQuality` −1e30 in the layering gate.

The screen tests the three matching defaults one at a time, on `fast` and `standard` of all four geometries (8 pairs, 32 mesh-only jobs including the 8 controls). The controls are re-meshed with today's code, not taken from Stage 1, so a control and its candidates differ only in the one value. A candidate that clears the screen goes on to full solves on all four benchmarks (`kind: "variants"`), together with the solver candidates already written (`linearUpwind` for U, ground layers). DrivAer skewness (about 15 on both presets) is not in the screen: it does not depend on the preset and is probably caused by the geometry, so it needs its own diagnosis first.

### Stage 2 screen results (2026-12-07)

Recorded with `sensitivity.py evaluate screen_<geometry> --record` (`benchmarks/sensitivity/archive/results/screen_*.json`). Stack = achieved / target layers, face-weighted over the body patches; first layer = share of body faces with at least one layer; Δ in points against the control from the same preset.

| Geometry | Preset | Control stack / first layer | `tet` Δ stack / Δ first | `nonortho` Δ stack / Δ first | `medial` Δ stack / Δ first |
| :--- | :--- | :---: | :---: | :---: | :---: |
| Ahmed 25° | `fast` | 0.951 / 0.960 | +2.8 / +1.8 FAIL (verdict worse) | +0.0 / +0.5 FAIL | +0.2 / −3.8 FAIL |
| | `standard` | 0.875 / 0.932 | +4.8 / −0.1 FAIL | +1.1 / +1.7 FAIL | +0.0 / −1.0 FAIL |
| Tyrrell h/c 0.112 | `fast` | 0.498 / 0.649 | +11.4 / +7.8 **PASS** | +15.8 / +11.9 **PASS** | −0.6 / −0.6 FAIL |
| | `standard` | 0.725 / 0.834 | +2.1 / −1.7 FAIL (verdict worse) | −6.2 / −0.5 FAIL (verdict worse) | −9.4 / −2.5 FAIL (verdict worse) |
| Tyrrell free air | `fast` | 0.670 / 0.733 | +4.9 / +3.5 FAIL | −0.1 / +5.3 **PASS** | +2.5 / +1.3 FAIL |
| | `standard` | 0.758 / 0.717 | +3.5 / +4.7 FAIL | +1.0 / +5.0 FAIL | −11.0 / −0.4 FAIL |
| DrivAer | `fast` | 0.288 / 0.531 | +45.2 / +37.7 FAIL (cells +33 %) | +1.5 / +2.1 FAIL | +1.5 / +3.0 FAIL |
| | `standard` | — | not run (cancelled) | not run | not run |

**Verdict: no candidate goes on to full solves.** Under the rule fixed before the runs, a candidate must do no harm on any pair. Each one harmed at least one pair, so the four DrivAer `standard` jobs (about 450 core-hours) could no longer change the decision and were cancelled before they started. Findings:

- **`tet` (layering `minTetQuality` −1e30) is what DrivAer's layers need, at a price.** It nearly fills the DrivAer `fast` stack (0.29 → 0.74), but checkMesh then reports faces whose tet decomposition has low quality or negative volume, on every geometry: 97 (Ahmed `fast`), 251 (Tyrrell `standard`), 71,432 (DrivAer `fast`). That is exactly what the rule guards against. The +33 % cells that failed it on DrivAer are mostly the added layers; the cell limit is kept as written, and any looser limit would have to be fixed before a new screen. The recorded Tyrrell benchmark runs use the same −1e30 setting.
- **`nonortho` (layering `maxNonOrtho` 70) helps the coarse Tyrrell meshes only.** Tyrrell `fast` +16 points; almost nothing on DrivAer, and it worsens the Tyrrell `standard` verdict.
- **`medial` (`maxThicknessToMedialRatio` 0.5) does not help.** It gains nowhere and lowers the stack on both Tyrrell `standard` meshes.
- **The controls reproduce Stage 1 exactly** (DrivAer `fast` 2,355,359 cells, stack 0.288; Tyrrell `standard` 3,524,268 cells), so the comparisons are clean.

### DrivAer skewness diagnosis and contact screen (2026-12-07)

Both DrivAer meshes fail the usability check on skewness (15.4 on `fast`, 16.0 on `standard`, limit 6). A serial `checkMesh -writeSets vtk` on the `fast` screen control located the 71 highly skewed faces. 62 of them lie on the ground at the two front tyre contact patches (x ≈ −0.02…+0.04 m, |y| ≈ 0.827–0.830 m). There the tyre shoulder overhangs the 1 mm plinth edge (|y| ≈ 0.816 m) 2.0–2.5 mm above the ground, a gap that the level-5 (7.2 mm) cells cannot fill. The other 9 are single faces on the wheels, one body side and the underbody. The body STL's 5,628 self-intersections are mostly under the floor (z ≈ −0.1 m) and are not where the contact faces are. RapidFOAM has no contact-patch treatment, so every car resting on its wheels meets this.

`screen_drivaer_contact` (thresholds fixed before the run; `results/screen_drivaer_contact.json`):

| Variant | Cells | Max skewness | Highly skewed faces | Verdict |
| :--- | ---: | ---: | ---: | :--- |
| control (`fast` as shipped) | 2.36 M | 15.4 | 71 | control |
| level-7 contact boxes | 3.12 M (+33 %) | 7.3 | 5 | FAIL (max skewness 7.3 > 6) |
| level-8 contact boxes | 4.44 M (+88 %) | 7.3 | 5 | FAIL (cells +88 %; max skewness 7.3 > 6) |

Neither candidate passes: the car still has a face above 6. The boxes do remove every skewed face at the contact patches. The 5 that remain on the level-7 mesh are among the 9 non-contact faces of the control (two on the underbody, one on the body side, one on each rear wheel at hub height), which is why both boxes stop at the same 7.3. Level 8 adds 1.3 M cells and fixes nothing more than level 7. Two separate problems remain before DrivAer can be scored: an automatic contact-patch refinement (level 7 is enough here, for about a third more cells on `fast`) and the last few faces on the wheels and body, which are likely geometry defects (not yet confirmed).

**The faces left on the level-7 mesh (checked 2026-12-07).** Cell skewness written by `checkMesh -writeFields` shows that only two cells are above the limit of 6; the STL around each skewed face was probed for triangle quality, open edges and self-intersections:

| Location | Cell skewness | STL within 30 mm of the face |
| :--- | ---: | :--- |
| rear underbody, x 2.85 m (near the rear axle) | 7.33 | poor tessellation: 322 of 1,440 triangles are slivers (< 5°), edges down to 0.018 mm |
| body side, x 0.93 m, 1.06 m above the ground (probably the mirror) | 7.00 | clean: 1 sliver in 1,799 triangles, smallest edge 0.37 mm |
| underbody, x 1.12 m | 5.21 | clean triangles, but 8 body self-intersection points within 50 mm (nearest 9 mm) |
| rear wheels (both sides, rim) | 4.14 | 219 slivers in 617 triangles, min angle 0.5° |

No open edges lie within 100 mm of any of them. So one failing face is at a badly tessellated part of the workshop STL, and the other is at a small, cleanly tessellated detail that the `fast` surface cells (14–29 mm) resolve poorly; the self-intersections only produce a face below the limit. The second one is a meshing question that a preset setting might answer; the first needs a cleaner STL or a local fix.

### Stage 2 plan: wing lift (written 2026-12-07, before any wing-study run)

The presets miss lift on the Tyrrell wing (h/c 0.112: `fast` −13.3 %, `standard` −22.8 %; free air: `fast` −16.2 %, `standard` −12.3 %). Writing these studies showed why `standard` sits in the buffer layer. Its y⁺ 30 target is clamped to y⁺ 17.5, because the first layer may not exceed `maxFaceThicknessRatio` (0.5) × the 1.15 mm level-5 surface cell (0.58 mm); the generator warns about this. The realised mean wing y⁺ is about 22, against 68 on `fast` and 1.7 on `fine`. The thickest layer `layers.y_plus_fit` can build there (ratio cap 0.8) is y⁺ ≈ 27, so a y⁺ 60 variant cannot be built at all and the study tests y⁺ 27 instead. Each candidate is solved next to an unchanged control of the same preset (16 runs in all), and is scored on how much it shrinks the lift error.

Design notes:

- **Near-wall layers are pinned in each grid study**, so only the background density changes. On the Ahmed body the `standard` y⁺ 30 target is clamped differently at each mesh level (first layer 0.58 / 0.54 / 0.36 mm), which would mix a wall-treatment change into the ladder; the ladder therefore uses an absolute 0.36 mm first layer (y⁺ ≈ 19) at all three levels and runs its own medium mesh. The recorded run is shown next to it, which also measures the first-layer effect. The Tyrrell layers are already absolute (15 µm), so the recorded run is the medium level.
- **y⁺ 50 cannot be built on the Ahmed `standard` mesh**: the 1.09 mm surface cells cap the first layer at y⁺ ≈ 28 (`maxFaceThicknessRatio` 0.5). The variant uses y⁺ 45 with `layers.y_plus_fit`, which raises the ratio to 0.79; the result therefore also reflects that thicker layer cap.
- **Not covered:** the ω wall-function blending (not configurable in RapidFOAM yet), a transition model (needs `kOmegaSSTLM` support and a working y⁺ ≈ 1 preset first) and rotating wheels (not supported).

### Stage 2 wing-lift results (2026-12-07)

Recorded with `sensitivity.py evaluate wing_tyrrell026_<case> --record` (`benchmarks/sensitivity/archive/results/wing_*.json`). Errors are signed % of the benchmark reference; Δ is the change in |error| against the control of the same preset, in points (negative = closer to the measurement). A candidate passes a run when Δ C<sub>L</sub> ≤ −3 and Δ C<sub>D</sub> ≤ +3.

| Preset | Variant | h/c 0.112: C<sub>L</sub> err (Δ) | h/c 0.112: C<sub>D</sub> err (Δ) | Free air: C<sub>L</sub> err (Δ) | Free air: C<sub>D</sub> err (Δ) | Cells (h/c 0.112 / free air) | Verdict |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `fast` | control | −13.4 % | +25.1 % | −16.2 % | +85.3 % | 0.34 M / 0.61 M | control |
| | `linearUpwind` | −25.5 % (+12.1) | +18.7 % (−6.4) | −16.1 % (−0.1) | +63.4 % (−21.9) | same | FAIL both (h/c 0.112 run completed, not converged) |
| | ground layers (5) | −35.0 % (+21.6) | +15.9 % (−9.3) | −16.2 % (0.0) | +85.3 % (0.0) | 0.38 M / 0.65 M | FAIL both |
| `standard` | control | −22.8 % | +8.6 % | −12.3 % | +56.2 % | 3.52 M / 8.36 M | control |
| | `linearUpwind` | −18.7 % (−4.1) | +4.2 % (−4.4) | −9.6 % (−2.8) | +48.8 % (−7.3) | same | PASS h/c 0.112, FAIL free air |
| | ground layers (8) | −24.0 % (+1.2) | +7.3 % (−1.4) | −12.5 % (+0.1) | +55.5 % (−0.6) | 3.77 M / 8.55 M | FAIL both |
| | y⁺ 27 (`y_plus_fit`) | −12.4 % (−10.4) | +12.5 % (+3.8) | −12.4 % (+0.1) | +60.4 % (+4.2) | 3.44 M / 8.07 M | FAIL both (C<sub>D</sub>) |
| | `fine`'s y⁺ 1 stack | −14.3 % (−8.5) | +4.6 % (−4.0) | −11.5 % (−0.8) | +52.5 % (−3.6) | 5.19 M / 9.97 M | PASS h/c 0.112, FAIL free air |

**Verdict: no candidate becomes a proposed default.** The rule fixed before the runs needs a PASS on both Tyrrell cases for the same preset; none has one, so nothing goes on to Ahmed and DrivAer. The controls reproduce Stage 1 (`standard` exactly; `fast` within 0.1 points), so the comparisons are clean. Findings:

- **Free-air lift does not respond to any of these changes.** Its error stays at −16 % (`fast`) and −9.6 to −12.5 % (`standard`) whatever the scheme, ground treatment or near-wall resolution, including the y⁺ 1 stack. Free-air drag stays 49–85 % high. As in Stage 1, the remaining free-air error does not come from these mesh or scheme defaults.
- **Near the ground, near-wall resolution matters for lift.** Moving `standard` out of the buffer layer, in either direction, recovers 8–10 points of lift (y⁺ 27: −12.4 %; y⁺ 1: −14.3 %). y⁺ 27 does so at a cost of 3.8 points of drag; the y⁺ 1 stack improves both but needs 47 % more cells. Neither helps in free air.
- **`linearUpwind` lowers the drag error in all four runs** (−4 to −22 points), and helps `standard` lift a little (−4.1 and −2.8 points; free air misses the bar by 0.2). On `fast` near the ground it costs 12 points of lift and the run does not converge, so it is not a candidate for `fast`.
- **Ground layers help nowhere** and cost `fast` 22 points of lift at h/c 0.112. In free air they change nothing, as expected (the ground is far away).
- **Not explained yet:** the y⁺ 1 variant has the same mesh size as the recorded wall-resolved benchmark run (5,189,509 cells) but gives −14.3 % lift against the recorded −10.8 %. The recorded run carries benchmark-specific settings that the preset-based variant does not, so the 3.5-point gap may come from those; this has not been checked.

### Stage 2 plan: confirming `linearUpwind` on `standard` (written 2026-12-07, before any confirmation run)

The wing rule above needs a 3-point lift gain on every case and allows no trade between lift and drag, so a change that improves both coefficients everywhere can still fail on one small number. `linearUpwind` on `standard` did exactly that: lift −4.1 and −2.8 points, drag −4.4 and −7.3 points, same mesh and cost, FAIL on the free-air lift (2.8 < 3). It is **not** re-scored with a looser rule: a rule written after seeing which candidate came close would be fitted to that result. Instead the wing studies count as exploratory, and the candidate is confirmed under a trade-off rule on four cases that played no part in choosing it (`confirm_*.json`, thresholds and decision fixed now):

- **Targets, Tyrrell h/c 0.224 and 0.448:** PASS when the weighted change ⅔ ΔC<sub>L</sub> + ⅓ ΔC<sub>D</sub> (in \|error\| points against the control) is −3 or better, neither coefficient's \|error\| grows by more than 5 points, both runs are usable and converged, and cells grow by at most 25 %. Lift carries more weight because downforce is what the team designs for.
- **Checks, Ahmed 25° and DrivAer (drag only):** PASS when \|C<sub>D</sub> error\| grows by at most 3 points, cells by at most 25 %, and the candidate is usable whenever the control is. DrivAer `standard` is unusable for reasons that do not depend on the scheme (tyre-contact skewness, the STL), so its two runs are compared do-no-harm only while they share the same fatal mesh issues and neither diverged; that is weaker evidence and the verdict says so.
- **Order and decision:** Tyrrell h/c 0.224, h/c 0.448 and Ahmed run first (6 runs, 16 cores each). DrivAer (2 runs, about 2,000 core-hours) runs only if all three PASS. `linearUpwind` becomes the proposed `standard` default only if all four PASS; one FAIL ends the confirmation. `fast` is not a candidate (it lost 12 points of lift at h/c 0.112 and did not converge).

### Stage 2 confirmation results (2026-12-08)

Recorded with `sensitivity.py evaluate confirm_<case> --record` (`benchmarks/sensitivity/archive/results/confirm_*.json`). Δ in \|error\| points against the control (negative = better); net = ⅔ ΔC<sub>L</sub> + ⅓ ΔC<sub>D</sub>. All six runs converged; the candidate's mesh is identical to its control's.

| Case | Role | C<sub>L</sub> error: control → candidate (Δ) | C<sub>D</sub> error: control → candidate (Δ) | Net | Cells | Hours (control / candidate) | Verdict |
| :--- | :--- | :---: | :---: | :---: | ---: | :---: | :--- |
| Tyrrell h/c 0.224 | target | −11.2 % → −8.7 % (−2.5) | +23.9 % → +17.7 % (−6.1) | −3.7 | 3.77 M | 1.90 / 0.90 | PASS |
| Tyrrell h/c 0.448 | target | −11.0 % → −3.4 % (−7.7) | +33.8 % → +25.0 % (−8.8) | −8.1 | 3.83 M | 1.60 / 1.28 | PASS |
| Ahmed 25° | check | not scored | −0.9 % → +4.0 % (+3.1) | — | 6.14 M | 4.46 / 6.47 | **FAIL** (C<sub>D</sub> error +3.1 pts > 3) |

**Verdict: the confirmation ends; `standard` keeps `limitedLinear 1` for U.** The rule fixed before the runs needs all four cases to PASS, and Ahmed fails, so the DrivAer check is not run. The Ahmed miss is small (3.14 points against a limit of 3, recomputed from the results file: body C<sub>D</sub> 0.2964 → 0.3110), but the rule is not changed after the result.

What it shows:

- **On the wing `linearUpwind` is better at every ground height tested.** It passed both fresh cases, and over all four `standard` Tyrrell runs (these two and the two exploratory ones) it lowered the drag error every time (−4.4 to −8.8 points) and the lift error every time (−2.5 to −7.7 points), at the same mesh and no extra solve time.
- **On the Ahmed body it moves drag 4.9 % up**, from almost exactly the measurement (−0.9 %) to +4.0 %, still well inside the benchmark's ±15 % band. It also needed 26 % more iterations to converge there (2,220 against 1,766) and 45 % more wall-clock time.
- **What this supports** is guidance, not a default: for wings and other aero devices, `schemes.div_U = "bounded Gauss linearUpwind grad(U)"` on `standard` is the better-tested choice; for bluff car bodies the shipped scheme is at least as good on the evidence so far.

### Stage 2 plan: the layering tet-quality gate in full solves (written 2026-12-08, before any run)

The mesh screen rejected `tet` (layering `minTetQuality` −1e30) on checkMesh face-tet errors and DrivAer cell growth, but it is the only candidate that builds the layers complex geometry is missing (DrivAer `fast` stack 0.29 → 0.74). OpenFOAM's own note on this setting is that a positive tet quality is needed for particle tracking; RapidFOAM generates no streamlines, probes or Lagrangian clouds, and the finite-volume solve does not use the tet decomposition. The `fine` preset and the recorded Tyrrell runs already use −1e30. So the screen judged a proxy. This study judges what matters for the team, forces and convergence, in full solves (`tet_*.json`). The screen is not re-scored.

- **Rule, per run against its control:** neither scored coefficient's \|error\| grows by more than 3 points (Tyrrell: lift and drag; Ahmed and DrivAer: drag), the run status is no worse than the control's (converged, completed, incomplete, diverged), and the run is usable whenever its control is. DrivAer is compared do-no-harm only while both runs share the same fatal mesh issue (tyre-contact skewness) and neither diverged.
- **Reported, not judged:** face-tet error counts, mesh verdicts and cells. The extra cells are the prism layers the preset specifies; the +33 % on DrivAer `fast` was already known from the screen, so a cell limit chosen now could not be neutral, and none is set.
- **Order and decision:** all `fast` runs and the Ahmed and Tyrrell `standard` runs first (14 runs); DrivAer `standard` (about 2,000 core-hours) only if all of those PASS. The setting becomes the proposed layering default for `fast` and `standard` only if every run PASSES; one FAIL ends it.

### Stage 2 tet-gate results (2026-12-08)

All 14 runs finished; scored with `evaluate --record` (`results/tet_*.json`). Changes are in \|error\| points against the control of the same preset.

| Case | `fast` | `standard` |
| :--- | :--- | :--- |
| Ahmed 25° | PASS (C<sub>D</sub> +7.7 % → +7.1 %, −0.6) | PASS (−0.9 % → −0.9 %, −0.0) |
| Tyrrell, h/c 0.112 | **FAIL**: C<sub>L</sub> −13.3 % → −25.6 % (+12.3) | PASS (C<sub>L</sub> +0.5, C<sub>D</sub> −0.5) |
| Tyrrell, free air | **FAIL**: C<sub>D</sub> +85.3 % → +93.1 % (+7.7) | PASS (C<sub>L</sub> −0.1, C<sub>D</sub> −0.1) |
| DrivAer | PASS, shared mesh issue (C<sub>D</sub> +13.5 % → +13.5 %) | not run |

Two `fast` runs fail, so under the rule fixed in advance the setting is not adopted and DrivAer `standard` was not run. On `standard` it changed the forces by at most 0.5 points either way. On DrivAer `fast` the layers were much more complete (stack 0.29 → 0.74 of target) and the drag did not move, so building the layers did not improve the forces anywhere it was measured. This closes Stage 2; the presets are now being rebuilt from scratch (section 10).

Commands:

```bash
python benchmarks/sensitivity.py list
python benchmarks/sensitivity.py generate <study>            # writes cases/sens_<study>_<variant>/
# solve each case (sbatch run.sh), then:
python benchmarks/sensitivity.py evaluate <study> --record   # writes sensitivity/results/<study>.json
```

The finished studies of sections 7–10 (specs, recorded results and notes) were moved to
`sensitivity/archive/` on 2026-12-16 so that `sensitivity/` holds only the current plan
(`notes/mesh_setting_from_zero.md`, `drafts/`, `spaces/`). They are kept unchanged as the record; to
re-run one, copy its spec back to `sensitivity/`.

### Prism layers at the endplate and across geometries (2026-12-13)

Full write-ups: [`sensitivity/archive/notes/endplate_layers.md`](sensitivity/archive/notes/endplate_layers.md) and [`sensitivity/archive/notes/global_layer_settings.md`](sensitivity/archive/notes/global_layer_settings.md). In-band means the first wall cell is within 1.5 × its target height either way (`cfmesh/wall_cells.py`).

- **Where the endplate loses its layers (Stage A, diagnosis).** On the wall-resolved Tyrrell mesh (h/c 0.112) only 35.1 % of the endplate area has an in-band first cell, against 88.9 % on the wing. The loss is worst within 20 mm of the wing (43 % of the endplate area, 19.8 % in-band); the failing first cells are too thick, not missing.
- **Mesh-only screen (Stage B).** Four settings pass: endplate surface level 6 (69.3 % in-band, +8 % cells), `minMedialAxisAngle` 130 (51.0 %), `nSmoothThickness` 5 (46.9 %), and an endplate-only 20-layer stack (77.9 %, reported separately because it changes the stack itself). `nMedialAxisIter` 3 fails: it halves the wing's first cells (wing in-band 2.4 %). `featureAngle` 80 fails on the wing guard. No force has been measured yet; the full-solve stage waits for the screen below.
- **Global layer settings screen (running).** The two global settings that passed, and both together, are screened on seven pairs of geometry and preset, with every part guarded on its own. A setting that passes still needs a force check before it can become a default.
- **A hybrid snappyHexMesh / cfMesh mesh** was tried as another way to keep the layers and failed its Stage 1 on both benchmarks (in-band fell 8.4 and 7.8 points); see [`cfmesh/archive/HYBRID.md`](cfmesh/archive/HYBRID.md).

## 10. Rebuilding the presets (plan fixed 2026-12-08, before any rebuild run)

Stage 2 changed the old defaults one setting at a time and found no change that helped everywhere. The presets are now rebuilt from scratch: any setting may change, tested as widely as needed, judged against wind-tunnel data on more geometries. This section fixes the rules before any rebuild run; they are not changed after results.

**Cost/wall-time bands.** Earlier rounds used these as hard limits; in the mesh-setting study they are **reporting/reading bands on the Pareto front only** — no point is rejected by a band, and the preset(s) are chosen at the end by owner decision. A setting that reaches its `maxGlobalCells` cap is still out (gate).

| Preset | Use | Cells (half car) | Wall time | Accuracy aimed for |
| :--- | :--- | :---: | :--- | :--- |
| `fast` | comparing design changes, many a day | 3–5 M | ≤ 1 h on 32 cores | direction and ranking of changes right; about ±10–15 % |
| `standard` | design decisions | 10–15 M | ≤ 4 h on 64 cores | C<sub>D</sub> about ±5 %, C<sub>L</sub> about ±10 % |
| `fine` | final numbers | 30–40 M | ≤ 12 h on 128 cores | close to the tunnel's own scatter; forces that stop changing with refinement |

Sources for the sizes: a Formula Student full car converged at about 20–25 M cells (whole car) [16]; on the DrivAer fastback, RANS drag error fell from 8.2 % at 6 M to 2.2 % at 24 M cells (whole car) [17]; our runs cost about 10 core-hours per million cells, meshing included. The accuracy column is reported, not a gate: if a preset cannot reach it within its budget, that is reported and the budget is not raised without a decision.

**Gates (every case, every candidate):** the mesh has no fatal issue, the run does not diverge, forces are present, the run is iteratively converged (or within the cap tolerance, plan §5), and the cell cap is not reached. The EV car is the binding budget case and is gated like any study geometry; `motorBike` is reported only. The fixed main gate uses ESI `minFaceWeight 0.05` (not the tutorial 0.02 override); the Phase 1 bar rules live in the mesh-setting study plan below.

**Score.** For each scored case, the error is in points of the reference: wings ⅔ |C<sub>L</sub> error| + ⅓ |C<sub>D</sub> error|, bodies |C<sub>D</sub> error| (plus lift where a case scores it); errors are relative percent of the reference. A preset's score is the mean over geometry families; trend scores are reported separately. **Selection is not a hard threshold or "lowest score within budget":** the search reports the whole feasible error-versus-cost Pareto front and the owner chooses the shipped preset(s) at the end by explicit recorded decision (accuracy, robustness, mesh stability, wall time/cost); the budget windows are reading bands only. The Zerihan two-element cases are free-transition data scored with a fully turbulent model; they stay in the score but their family is flagged.

**Tuning and test cases (current plan).** Tuning: the 10 frozen cases — Ahmed 0°, 12.5°, 25°, 35°; Tyrrell h/c 0.112 and free air; the three Zerihan cases; Windsor without wheels. Budget: the team's EV half car (binding, private); reference: OpenFOAM `motorBike` (reported, never a gate). Test-only (never tuned; used only in Phase 4/5 if built): Ruhrmann & Zhang diffuser body and an isolated wheel. Varney's DrivAer and a new wing family are out of scope; held-out/test cases never enter the preset decision.

**New cases.** Each new benchmark gets its reference and tolerance written before its first run. The old held-back/new-car plans (Tyrrell h/c 0.224/0.448, Windsor in yaw, DrivAer hp-F, Loughborough rear shapes) are withdrawn from the current selection flow; Varney DrivAer is out of scope.

**Decisions.** The owner chooses the shipped preset(s) after Phase 3 and the front confirmation from the measured front (confirmed, gate-passing and mesh-stability-passing candidates only) and records the reasons in the decision template; `c09`/legacy baselines are Phase 5 reporting only.

**First step:** Phase 1 step 1 (anchors, noise, thin-stack ratio and early solves) was approved and submitted 2026-12-18 and finished/evaluated the same day (168 jobs: 164 completed, 4 failed mesh outcomes; results in `sensitivity/spaces/phase1_step1_results.json` and the companion [`sensitivity/notes/mesh_setting_from_zero_results.md`](sensitivity/notes/mesh_setting_from_zero_results.md), including the conservative r = 0.17 fallback). Phase 1 step 2(a) (iteration budgets and cap sweeps, 252 runs) was submitted 2026-12-18 and finished/evaluated 2026-12-19 (252 jobs completed; gated 95 pass / 136 fail; results in `sensitivity/spaces/phase1_step2a_results.json`) and the pre-registered point-A plateau rule selected `nSolveIter` 300 / `nFeatureSnapIter` 20 / snap `nRelaxIter` 20 / layer `nRelaxIter` 60 / `nLayerIter` 75. Because three counts (`nSolveIter`, `nFeatureSnapIter`, layer `nRelaxIter`) did not settle, an owner-declared pre-run extension (higher levels only, 72 mesh-only runs; specs in `sensitivity/spaces/phase1_step2a_extension_specs.json`) was submitted and finished/evaluated 2026-12-19 (72 jobs completed; gated 27 pass / 39 fail; results in `sensitivity/spaces/phase1_step2a_extension_results.json`); the combined-level rule still found them unsettled at the new largest levels and recorded the final budgets `nSolveIter` 500 / `nFeatureSnapIter` 30 / snap `nRelaxIter` 20 / layer `nRelaxIter` 120 / `nLayerIter` 75. The step 2(b) (`auto_gap`, 24 runs) specs were regenerated with those final budgets (`sensitivity/spaces/phase1_step2b_specs.json`) and await the owner's go-ahead (the owner recorded an engineering decision to keep the current auto_gap extra-level setting while still running the 2(b) check); later steps await their own go-aheads. See the mesh-setting study plan.

**Search tool.** A study of kind `search` (`benchmarks/sensitivity.py`) holds a `space` of settings, each with a list of values, and samples `n_samples` combinations from it with a seeded Latin hypercube: every value of a setting appears about equally often, and the seed is fixed in the study file before any run. Combination `c00` is the preset as shipped. Every combination runs on every tuning case, with the benchmark-specific mesh, layer and solver settings removed first (`common_overrides`), so each run is "the preset plus this combination". `evaluate` applies the gates and the score above, ranks the combinations, breaks ties within `tie_pts` on core-hours, and checks the leaders against the budget on a car (`--role budget`: DrivAer as a half model, wall time scaled linearly to the budget's cores; a full-model budget case, `full_model: true`, has its cells halved). *Correction, 2026-12-10:* round 1 first ran the budget case as the full car and halved only its cells, so its 1 h check was about twice as strict as the half-car budget; it now runs as a half model, the leaders already checked are rerun that way, and the study file records the change (`corrections`). Two budget gates are optional per study: `thresholds.budget_layer_coverage_min` (a combination is out when its budget run kept prism layers on less than that fraction of the wall faces, from snappyHexMesh's last `Extruding N out of M faces` line; coverage that cannot be read is not a pass) and `thresholds.budget_gate_diverged` (out when the budget run diverged); round 1 uses neither. A case may set `"score": "lift"` to be scored on its |C_L| error alone (drag still reported). `fixed_combos` adds named reference combinations (chosen before the round, with a `note` saying why) after the sample; they are scored like the rest. `thresholds.heldback_compare` set to `"family"` compares each held-back family with the same family's tuning score instead of the held-back mean with the overall score (the default, `"overall"`). Held-back cases run with `--role heldback`. Large geometry files are symlinked into the cases rather than copied. Instead of a `space`, a study may name a `design` file (a path relative to the study folder, written by `benchmarks/preset_space.py pool`): its points become the combinations in their order, numbered from `c01`, and their settings may be nested dotted keys such as `mesh_params.ground_gap.level`. `strip_benchmark_mesh: true` makes `check` list any benchmark setting under `mesh_params`, `layers`, `mesh_regions` or `mesh_quality` that the study neither removes nor searches, and generation stop when a case's merged config does not hold a searched value. The from-zero study's draft is `sensitivity/drafts/preset_from_zero.json`; the `drafts/` folder is not read as studies. The ranking/budget-gate behaviour described here is the legacy round 1/2 study evaluator; the from-zero study follows the plan's Pareto-front and owner-decision rules in §6 and `benchmarks/phase1.py`.

```bash
python benchmarks/sensitivity.py plan search_fast_r1                  # the combinations and run count
python benchmarks/sensitivity.py generate search_fast_r1 [--combo c07] [--role tuning|heldback|budget]
python benchmarks/sensitivity.py evaluate search_fast_r1 --record
```

**Round 1 (`search_fast_r1`, fixed 2026-12-08, run and recorded 2026-12-11; outcome in `sensitivity/archive/notes/search_fast_r1.md`, no preset shipped):** `fast` only; 30 sampled combinations plus `c00` on the ten tuning cases (310 runs). Settings searched: `cells_per_length` 14–28, `surface_level` [2,3] to [4,5], `edge_level` 4–6, `near_wake_level` 1–3, 3/5/8 layers, y<sup>+</sup> 30/50/100, expansion ratio 1.1/1.2, ground layers off/on, `limitedLinear` or `linearUpwind` for U, 500/800/1200 iterations, and `auto_size` off/on (a heuristic; making it a default stays a team decision). Round 1 narrows the space for a second, focused round; it does not ship a preset by itself.

**Round 2 (`search_fast_r2`, fixed 2026-12-11, run and recorded 2026-12-13; outcome in `sensitivity/archive/notes/search_fast_r2.md`, `c09` shipped as `fast`):** `fast` only; 20 sampled combinations, `c00` and the fixed reference `r1c20L` on the same ten tuning cases (220 runs). Settings searched: `cells_per_length` 20–32, `surface_level` [3,4]/[3,5]/[4,5], `edge_level` 4/5, `near_wake_level` 1/2, `auto_size` off/on with `max_surface_level` 4/5, 5/6/8 layers, y<sup>+</sup> 30/40/50, expansion ratio 1.15/1.2, ground layers off, `limitedLinear` or `linearUpwind`, 1200/1600/2000 iterations. Changes from round 1: the free-air Tyrrell case is scored on lift only; the car budget run is also out if it diverges or keeps prism layers on less than 50 % of the car's wall faces; the held-back cases add the Windsor body with wheels, and each held-back family is compared with its own tuning score. Outcome (`sensitivity/results/search_fast_r2.json`): **`c09`** is the sole post-budget survivor and uncontested leader — tuning 12.89 vs `c00`'s 16.43 (improving all four families), DrivAer half-car 1.66 M cells / 0.74 h on 32 cores / 69.3 % layers, and held-back 12.93 with zero flagged families (Tyrrell 19.03 vs 15.06, wheeled Windsor 6.82 vs 3.97). Shipped as the new `fast` preset (`cells_per_length` 28, `surface_level` [3, 4], `edge_level` 4, `near_wake_level` 2, 8 layers, y<sup>+</sup> 30, expansion 1.15, `end_time` 1600).

**`standard` round 1 (`search_standard_r1`, fixed and submitted 2026-12-13; **stopped by the user 2026-12-14 at 9 of 210 runs, no result recorded**; log in [`sensitivity/archive/notes/search_standard_r1.md`](sensitivity/archive/notes/search_standard_r1.md)):** 20 sampled combinations plus `c00` on the ten tuning cases (210 runs, cases in the cluster's project space). Settings searched: `cells_per_length` 24–36, `surface_level` [3,5]/[4,5]/[4,6], `edge_level` 5–7, `near_wake_level` 2/3, 5/8/10 layers, y<sup>+</sup> 20/30/40, expansion 1.1/1.15/1.2, U convection `limitedLinear 1` / `linearUpwind`. End time is fixed at 2500 (Ahmed 35° 4500), not searched. Budget case: DrivAer half car on 64 cores, out above 15 M cells or 4 h. **Found before any result:** the first layer is capped at `maxFaceThicknessRatio` × the finest surface cell, and the cap cut it in 131 of the 210 cases, often into y<sup>+</sup> 5–30. Most combinations therefore do not build the y<sup>+</sup> they are labelled with; the search still scores what each builds, and its report now gives the built y<sup>+</sup> next to the target.

**Mesh-setting study from zero (plan approved 2026-12-14; revision 15 of 2026-12-18, pre-registered at tag `mesh-setting-study-from-zero-v15`; Phase 1 step 1 finished and recorded 2026-12-18, step 2(a) finished/recorded 2026-12-19 with its pre-declared 72-run higher-level extension finished/evaluated the same day (final budgets 500/30/20/120/75; three counts still unsettled at the largest level and recorded), step-2(b) specs regenerated and awaiting go-ahead, later steps awaiting go-ahead; [`sensitivity/notes/mesh_setting_from_zero.md`](sensitivity/notes/mesh_setting_from_zero.md), results log [`sensitivity/notes/mesh_setting_from_zero_results.md`](sensitivity/notes/mesh_setting_from_zero_results.md)):** replaces round 3 ([`preset_bayes_search.md`](sensitivity/archive/notes/preset_bayes_search.md), superseded, never run). Settings with a published best practice are fixed to it (fixed main gate ESI `minFaceWeight 0.05`); the other ten (surface size, level depth, edge, near-wake and new ground-gap refinement, wake length, y<sup>+</sup>, layer count, expansion ratio, U scheme) are searched from zero, without earlier tuned values or runs. **The search measures the whole feasible Pareto front only** (one multi-objective BoTorch search in an Apptainer container; 256-point initial design, up to 12 batches); preset(s) are chosen **at the end** from the measured front by an explicit owner decision — the cost/wall-time bands (EV half car: `fast` ≤ 1 h on 32 cores, `standard` ≤ 4 h on 64; OpenFOAM's `motorBike` is the published reference) are reading bands, not gates. Research core-hours are unconstrained. Phase 1 covers 12 study geometries (10 frozen tuning cases + EV + motorBike), three layer stacks at point A sizes (y⁺ 40/8/1.15, y⁺ 46/10/1.10, hardest y⁺ 46/12/1.05 from the pre-step-1 Windsor pilot), a 256-run resolution-V screen of 16 settings, a thin-stack ratio boundary experiment, a 2×2 scheme/wall-function check, solver robustness, a 2<sup>7</sup> refinement-geometry factorial and cost/band checks; its case generator/evaluator is `benchmarks/phase1.py`, the step-3 design is `sensitivity/spaces/phase1_step3_design.json`, the pre-step-1 pilot results are `sensitivity/spaces/phase1_pilot_results.json`, the step-1 results record is `sensitivity/spaces/phase1_step1_results.json`, the step-2(a) results record and plateau budgets are `sensitivity/spaces/phase1_step2a_results.json`, the extension results record and final combined budgets are `sensitivity/spaces/phase1_step2a_extension_results.json`, the generated step-2(b) specs are `sensitivity/spaces/phase1_step2b_specs.json`, the pre-declared step-2(a) extension specs are `sensitivity/spaces/phase1_step2a_extension_specs.json`, point B is re-picked to `surface_size` 0.0018 on the EV car (14.31 M cells), and the repeatability design is rebuilt on Ahmed 25° + EV. Validation follows ASME V&V 20 with GCI mesh-error estimates; held-out/test cases are untouched until Phase 4/5. Varney's DrivAer and a new wing family are out of scope; the Ruhrmann & Zhang diffuser body and an isolated wheel are test-only (isolated wheel test-only). `fine` follows in a later study.

## References

1. Ahmed, S. R., Ramm, G. & Faltin, G. (1984). Some salient features of the time-averaged ground vehicle wake. *SAE Technical Paper* 840300. doi:[10.4271/840300](https://doi.org/10.4271/840300)
2. Meile, W., Brenn, G., Reppenhagen, A., Lechner, B. & Fuchs, A. (2011). Experiments and numerical simulations on the aerodynamics of the Ahmed body. *CFD Letters*, 3(1), 32–39.
3. Lienhart, H. & Becker, S. (2003). Flow and turbulence structure in the wake of a simplified car model. *SAE Technical Paper* 2003-01-0656. doi:[10.4271/2003-01-0656](https://doi.org/10.4271/2003-01-0656)
4. Zerihan, J. (2001). *An Investigation into the Aerodynamics of Wings in Ground Effect*. PhD thesis, School of Engineering Sciences, University of Southampton. [eprints.soton.ac.uk/426058](https://eprints.soton.ac.uk/426058)
5. Zerihan, J. & Zhang, X. (2000). Aerodynamics of a single element wing in ground effect. *Journal of Aircraft*, 37(6), 1058–1064. doi:[10.2514/2.2711](https://doi.org/10.2514/2.2711)
6. Abbott, I. H. & von Doenhoff, A. E. (1959). *Theory of Wing Sections, Including a Summary of Airfoil Data*. Dover, New York.
7. Menter, F. R. (1994). Two-equation eddy-viscosity turbulence models for engineering applications. *AIAA Journal*, 32(8), 1598–1605. doi:[10.2514/3.12149](https://doi.org/10.2514/3.12149)
8. Menter, F. R., Kuntz, M. & Langtry, R. (2003). Ten years of industrial experience with the SST turbulence model. In *Turbulence, Heat and Mass Transfer 4*, Begell House, 625–632.
9. Spalding, D. B. (1961). A single formula for the "law of the wall". *Journal of Applied Mechanics*, 28(3), 455–458.
10. Roache, P. J. (1994). Perspective: a method for uniform reporting of grid refinement studies. *Journal of Fluids Engineering*, 116(3), 405–413. doi:[10.1115/1.2910291](https://doi.org/10.1115/1.2910291)
11. Celik, I. B., Ghia, U., Roache, P. J., Freitas, C. J., Coleman, H. & Raad, P. E. (2008). Procedure for estimation and reporting of uncertainty due to discretization in CFD applications. *Journal of Fluids Engineering*, 130(7), 078001. doi:[10.1115/1.2960953](https://doi.org/10.1115/1.2960953)
12. ASME (2009). *V&V 20-2009: Standard for Verification and Validation in Computational Fluid Dynamics and Heat Transfer*. American Society of Mechanical Engineers, New York.
13. Hupertz, B., Chalupa, K., Krueger, L., Howard, K., Glueck, H.-D., Lewington, N., Chang, J.-H. & Shin, Y.-s. (2021). On the aerodynamics of the notchback Open Cooling DrivAer: a detailed investigation of wind tunnel data for improved correlation and reference. *SAE Technical Paper* 2021-01-0958. doi:[10.4271/2021-01-0958](https://doi.org/10.4271/2021-01-0958)
14. Ashton, N. et al. (2024). DrivAerML: high-fidelity computational fluid dynamics dataset for road-car external aerodynamics. arXiv:[2408.11969](https://arxiv.org/abs/2408.11969)
15. Varney, M., Pavia, G., Passmore, M. & Crickmore, C. (2021). *Windsor Model Experimental Aerodynamic Dataset* (version 2). Loughborough University. doi:[10.17028/rd.lboro.13161284](https://doi.org/10.17028/rd.lboro.13161284)
16. SimScale (2020). Dynamis PRC Formula Student team, full-car CFD after mesh convergence studies, about 20–25 million cells. [simscale.com/blog/dynamis-prc](https://www.simscale.com/blog/dynamis-prc/)
17. Elrefaie, M., Morar, F., Dai, A. & Ahmed, F. (2024). DrivAerNet++: a large-scale multimodal car dataset with computational fluid dynamics simulations and deep learning benchmarks. arXiv:[2406.09624](https://arxiv.org/abs/2406.09624)
