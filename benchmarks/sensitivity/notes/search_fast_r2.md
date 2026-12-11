# search_fast_r2: run log and deviations

Study definition (question, decision rule, thresholds, seed): `../search_fast_r2.json`,
fixed on 2026-12-11 before any run. This log records what happened while the runs were
made, so the results file can be read with its context. Entries are factual and dated;
nothing here changes the decision rule. Cluster times are local (UTC+07).

Round 1 (`search_fast_r1`, its log in `search_fast_r1.md`) shipped no preset. Round 2's
changes from it, each set before any round-2 run, are listed in the study's `decision`:
lift-only scoring of the free-air Tyrrell case; two new budget gates (divergence, prism
layers on at least 50 % of the car's wall faces, combined over all parts); the fixed
reference combination `r1c20L`; the Windsor body with wheels as a held-back case; and
held-back scores compared family by family.

## Timeline

| Date (UTC+07) | Event |
| :--- | :--- |
| 2026-12-11 | Draft written after round 1's analysis (`benchmarks/sensitivity/drafts/`, not committed). Seed 20261211, 20 samples, `include_preset` true. |
| 2026-12-11 | Wheeled Windsor benchmark (`windsor_squareback_ww`, `f5c505e`) checked with the shipped fast preset before being added: job 338202, 1.93 h on 16 cores (`cpu-x3850x6-01`), 2500 iterations without meeting the convergence stop (drag ±1.0 %, lift ±5.6 % at the end). C_D 0.359 against 0.389 (−7.7 %, inside ±10 %); lift 0.089 against 0.1435 (reported only). 1.43 M cells; no fatal mesh defect (mesh rating "bad" on a min determinant of 1.9e-4 and wheel layer dropout); prism layers on 92 % of the body's faces but 34–36 % of the wheels'. Not part of this study's results. |
| 2026-12-11 | User agreed to keep the single combined 50 % layer gate (not a per-part check) for this round. |
| 2026-12-11 | `heldback_compare` ("family") added to `benchmarks/sensitivity.py` with tests; wheeled Windsor added as a held-back case (family windsor, 32 cores). Study approved by the user and frozen; moved to `benchmarks/sensitivity/search_fast_r2.json`. |

## Deviations and things a reader must know

None yet.
