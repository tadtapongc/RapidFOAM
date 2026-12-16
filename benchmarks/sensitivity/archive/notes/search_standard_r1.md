# search_standard_r1: run log and deviations

Study definition (question, decision rule, thresholds, seed): `../search_standard_r1.json`,
fixed on 2026-12-13 before any run. This log records what happened while the runs were
made, so the results file can be read with its context. Entries are factual and dated;
nothing here changes the decision rule. Cluster times are local (UTC+07).

This is the first search round for the `standard` preset. It follows `search_fast_r2`
(log in `search_fast_r2.md`), whose rules it keeps except where the study's `decision`
marks a change: the `standard` budget (15 M half-car cells, 4 h on 64 cores), and a fixed
end time (2500 iterations, 4500 for Ahmed 35°) in place of a searched one, because
`search_fast_r2`'s Ahmed 25° runs were read before the flow had settled (deviations 4–6
of that log).

**Stopped by the user on 2026-12-14 at 9 of 210 runs, all in `c00`–`c02`; no result is recorded and
the study is not resubmitted.** The preset rebuild continues under a new plan,
[`preset_from_zero.md`](../../notes/preset_from_zero.md), which does not use these runs. The cases stay in the
project space.

## Timeline

| Date (UTC+07) | Event |
| :--- | :--- |
| 2026-12-13 | User's choices before drafting: search as large as needed for the best preset (20 sampled combinations plus the preset, as in `search_fast_r2`); cases in the escience project space, not the home directory; end time fixed at 2500 (Ahmed 35° 4500), not searched. |
| 2026-12-13 | Draft written (seed 20261213, 20 samples, `include_preset` true), checked with `check_search` (no problems). Estimated cost 13,000–14,000 core-hours, about 4–5 days at the 192-core limit; `standard` cell counts had been measured only on Ahmed, Tyrrell and DrivAer. Approved by the user and frozen; moved to `benchmarks/sensitivity/search_standard_r1.json`. |
| 2026-12-13 | 210 tuning cases (c00–c20 × 10 benchmarks) generated on the cluster at commit `debd7b6` plus the study file copied in by scp (not yet committed; md5 `14eaf377c6b4f3324ae2c451528db4e6`), with `--role tuning --cases-root /work/project/escience/tadtapongc/RapidFOAM-cases/search_standard_r1`. No errors in the log. Checked: every `run.sh` has 24 h walltime and the planned core count (Tyrrell h0112 16, Windsor 64, the rest 32); `endTime` 2500, Ahmed 35° 4500; each combo's layer count and `div(phi,U)` match the plan on Ahmed 25°. |
| 2026-12-13 | All 210 case folders symlinked into the cluster checkout's `cases/` so the Web Studio lists them (its listing finds all 210, status Generated; the full listing of 458 cases took 19 s). Deleting a case from the Studio removes only the link. No jobs submitted yet. |
| 2026-12-13 13:28 | User approved submission. Throttled submitter `~/search_submit.sh` started (pid 13544, at most 20 of this study's jobs queued, combos c00–c20 in order; job IDs in `~/search_submit_search_standard_r1.log`), first job 338611. At 13:30, 3 jobs were running (80 cores) and the rest were waiting with reason Priority/Resources: the cluster was busy. |
| 2026-12-14 08:35 | Stopped at the user's request. Submitter (pid 13544, `frontend-03`) killed; 20 queued or running jobs cancelled with `scancel`, two of them running (`c00` Zerihan datum h0158 and h0395). `sacct`: 9 completed, 20 cancelled; the rest were never submitted. No data deleted. The user then replaced the round 3 plan with a from-zero study (`preset_from_zero.md`), approved the same day. |

## Deviations and things a reader must know

### 1. Most cases do not build the y⁺ they are labelled with (found 2026-12-13, read only)

**Finding.** The first layer is capped at `maxFaceThicknessRatio` (0.5, not searched) × the finest
surface cell (`layers._resolved` in each case's `case_config.json`; `meshing/layers.py`). The cap
cut the first layer in **131 of the 210 tuning cases**. `y_plus_fit` is off throughout, so no case
raised the cap, and no case hit the slot-gap stack cap.

| Target y⁺ | Cases clamped | y⁺ actually built |
| :--- | :--- | :--- |
| 20 | 16 of 70 | 20 everywhere in `c06` and `c14`; `c05`, `c08`, `c15` and `c20` clamped on both Tyrrell cases only (15–19); `c11` clamped on 8 of 10 benchmarks (9–16) |
| 30 | 59 of 80 | 7–30 |
| 40 | 56 of 60 | 9–40, mostly 15–29 |

y⁺ built per combination and benchmark (\* = clamped; values are the generator's estimate from
its u_τ, not a solved y⁺):

| Combo | Target | Ahmed 0° | Ahmed 12.5° | Ahmed 25° | Ahmed 35° | Tyrrell free air | Tyrrell h/c 0.112 | Windsor | Zerihan h0158 | Zerihan h0395 | Zerihan low h0395 | Clamped |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `c00` | 30 | 30 | 30 | 28\* | 28\* | 18\* | 18\* | 30 | 25\* | 25\* | 25\* | 7 of 10 |
| `c01` | 30 | 30 | 30 | 27\* | 27\* | 16\* | 16\* | 29\* | 23\* | 23\* | 23\* | 8 of 10 |
| `c02` | 30 | 20\* | 20\* | 13\* | 13\* | 8\* | 8\* | 14\* | 12\* | 12\* | 12\* | 10 of 10 |
| `c03` | 40 | 23\* | 23\* | 15\* | 15\* | 9\* | 9\* | 16\* | 13\* | 13\* | 13\* | 10 of 10 |
| `c04` | 30 | 27\* | 27\* | 18\* | 18\* | 11\* | 11\* | 19\* | 15\* | 15\* | 15\* | 10 of 10 |
| `c05` | 20 | 20 | 20 | 20 | 20 | 16\* | 16\* | 20 | 20 | 20 | 20 | 2 of 10 |
| `c06` | 20 | 20 | 20 | 20 | 20 | 20 | 20 | 20 | 20 | 20 | 20 | 0 of 10 |
| `c07` | 40 | 40 | 40 | 27\* | 27\* | 16\* | 16\* | 29\* | 23\* | 23\* | 23\* | 8 of 10 |
| `c08` | 20 | 20 | 20 | 20 | 20 | 15\* | 15\* | 20 | 20 | 20 | 20 | 2 of 10 |
| `c09` | 30 | 23\* | 23\* | 15\* | 15\* | 9\* | 9\* | 16\* | 13\* | 13\* | 13\* | 10 of 10 |
| `c10` | 30 | 30 | 30 | 30 | 30 | 22\* | 22\* | 30 | 30 | 30 | 30 | 2 of 10 |
| `c11` | 20 | 20 | 20 | 15\* | 15\* | 9\* | 9\* | 16\* | 13\* | 13\* | 13\* | 8 of 10 |
| `c12` | 40 | 40 | 40 | 27\* | 27\* | 16\* | 16\* | 29\* | 23\* | 23\* | 23\* | 8 of 10 |
| `c13` | 40 | 36\* | 36\* | 24\* | 24\* | 15\* | 15\* | 26\* | 21\* | 21\* | 21\* | 10 of 10 |
| `c14` | 20 | 20 | 20 | 20 | 20 | 20 | 20 | 20 | 20 | 20 | 20 | 0 of 10 |
| `c15` | 20 | 20 | 20 | 20 | 20 | 19\* | 19\* | 20 | 20 | 20 | 20 | 2 of 10 |
| `c16` | 40 | 36\* | 36\* | 24\* | 24\* | 15\* | 15\* | 26\* | 21\* | 21\* | 21\* | 10 of 10 |
| `c17` | 30 | 30 | 30 | 30 | 30 | 22\* | 22\* | 30 | 30 | 30 | 30 | 2 of 10 |
| `c18` | 30 | 18\* | 18\* | 12\* | 12\* | 7\* | 7\* | 13\* | 10\* | 10\* | 10\* | 10 of 10 |
| `c19` | 40 | 36\* | 36\* | 24\* | 24\* | 15\* | 15\* | 26\* | 21\* | 21\* | 21\* | 10 of 10 |
| `c20` | 20 | 20 | 20 | 20 | 20 | 19\* | 19\* | 20 | 20 | 20 | 20 | 2 of 10 |

**What it means for reading the results.**
- **The y⁺ factor is largely surface refinement under another name.** Where the cap applies, the
  first layer follows the finest surface cell, not the target. Combinations with different
  targets can build the same layers: `c09` (y⁺ 30) and `c11` (y⁺ 20) are identical on 8 of the
  10 benchmarks. A combination's y⁺ label must not be used to explain its score.
- **Many cases sit in the buffer layer** (y⁺ about 5–30), where the README already found the
  wall treatment weakest (`standard` on the Tyrrell wing). Examples: `c18` 7–18, `c02` 8–20,
  `c09` 9–23. The Tyrrell wing is hit hardest: only `c06` and `c14` build their target there;
  every other combination is clamped, to y⁺ 7–22.
- **The search itself stays valid.** It scores what each combination actually builds, and the
  same cap applies in normal use, so the leader is still a fair pick under the fixed rule.
  Nothing in the study is changed.
- **The shipped `fast` preset (`c09` of `search_fast_r2`) is not affected.** Its Ahmed 25°, both
  Tyrrell cases and Zerihan h0158 build the y⁺ 30 they ask for (checked on the
  `global_layer_settings` controls).

**Actions.**
- The round 1 results report gives each combination's built y⁺ next to its target.
- Round 2 is designed knowing this. *(2026-12-14: superseded. The from-zero plan searches the y⁺ the
  generator can build and rejects infeasible combinations instead of clamping them.)* Before it is drafted, decide whether it searches the y⁺
  actually built: either `y_plus_fit` on, or `maxFaceThicknessRatio` in the search space, so
  y⁺ 30–40 can be built on the finer surface levels.
