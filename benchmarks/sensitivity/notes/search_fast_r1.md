# search_fast_r1: run log and deviations

Study definition (question, decision rule, thresholds, seed): `../search_fast_r1.json`,
fixed on 2026-12-08 before any run. This log records what happened while the runs were
made, so the results file can be read with its context. Entries are factual and dated;
nothing here changes the decision rule. Cluster times are local (UTC+07).

## Timeline

| Date (UTC+07) | Event |
| :--- | :--- |
| 2026-12-08 11:23 | Wave 1 (combinations c00–c10, tuning cases) generated from the working tree that was later committed as `e5beeca`. |
| 2026-12-08 11:54 | Wave 1 submission starts (throttled submitter, at most 20 jobs queued). |
| 2026-12-08 12:37 | c01 Ahmed cases (0, 12.5, 25, 35 deg) regenerated and resubmitted; see deviation 1. |
| 2026-12-08 | Priority of 15 queued wave-1 jobs lowered (`nice=100`); see deviation 3. |
| 2026-12-08 22:00 | Wave 1 submission complete (110 cases, 114 jobs including the 4 retries). |
| 2026-12-09 00:07 | Waves 2–3 (c11–c30, 200 cases) generated at commit `cbe1526`. |
| 2026-12-09 00:29 | Waves 2–3 submission starts. |
| 2026-12-09 | Meshes of the finished cases removed to stay within the home quota; see deviation 4. |
| 2026-12-09 17:07 | c21 `zerihan_double_low_h0395` (job 337809) stopped by the divergence guard at iteration 140 (drag −3565 against a reference of 34.9). Mesh: 0.82 M cells, 1 bad face-tet, 13 small-determinant cells, max skewness 3.1, non-orthogonality 65. A gate failure ("diverged") under the rule, not a deviation; the processor folders are kept for inspection. The other two c21 Zerihan cases completed. |
| 2026-12-10 09:10 | All 310 tuning runs finished (309 completed, 1 diverged). Last cases thinned; round scored with `evaluate search_fast_r1 --record` at commit `7b4540d` (clean tree) on the cluster. Results: `../results/search_fast_r1.json`. Every scored run carries its job id. |
| 2026-12-10 09:35 | Budget step: DrivAer notchback (full model, `--role budget`) generated at `7b4540d` for the top five (c04, c25, c27, c16, c28; the user chose five so one failure needs no new queue wait) and submitted as jobs 337950–337954 (32 cores, 2 GB per core, 4 h limit). Generated from code after the ground change (deviation 6). With `auto_size` on, all five get surface level 6 on the car (capped) and `maxGlobalCells` 10 M, which equals the 5 M half-car budget, so a run that reaches the cap is out under the rule. |
| 2026-12-10 ~12:00 | Budget step, first look (c16 still running; not yet recorded with `evaluate`). Full-model cells: c04 13.67 M, c25 12.71 M, c27 8.52 M, c16 16.87 M, c28 10.11 M (half-car 6.83 / 6.35 / 4.26 / 8.43 / 5.06 M). No cap message in any snappy log. Mesh + solve hours on 32 cores from the logs: c04 1.25, c25 1.97, c27 2.28 (500 iterations, completed), c28 1.14, c16 2.86 and running. c04, c25 and c28 were stopped by the divergence guard at iterations 98–101; see deviation 7. c16 later hit its 4 h limit (TIMEOUT, job 337953). |
| 2026-12-10 16:02 | Half-car budget runs (deviation 8) generated at `c6f6a49` with the corrected study file (not yet committed; copied to the cluster checkout) and submitted: c04 338024, c25 338025, c27 338026, c16 338027, c28 338028, c09 338029, c26 338030, c20 338031, c30 338032, c24 338033, c00 338034. All have the symmetry plane and the fixed divergence guard. |
| 2026-12-10 ~21:30 | All 11 half-car budget runs ended: 9 completed, c26 and c24 stopped by the divergence guard (c26 lift 46 140 N against a 759 N median at iteration 136; c24 drag 91 656 N against 1 062 N at iteration 106; both real blow-ups). Preview with `evaluate` (not recorded): over budget c04 (6.44 M half-car cells, 2.54 h), c25 (5.98 M, 2.58 h), c27 (1.10 h), c16 (8.55 M, 3.49 h), c28 (1.86 h), c09 (1.35 h), c26 (6.26 M), c30 (1.23 h); within budget c20 (1.04 M, 0.39 h), c24 (1.66 M, 0.18 h, diverged so its hours cover only 106 iterations), c00 (1.08 M, 0.33 h). Every DrivAer mesh, c00 included, has skewness above 6 (6.2–11.0), the known workshop-STL defect; the rule does not gate DrivAer forces. With the over-budget combinations out, the rule's tie band (1.0 point from the best remaining, c20 at 15.46) holds c20, c24 (16.05) and c17 (16.29); the cost tie-break picks c24 (37.4 core-hours). c17 has no budget run. |
| 2026-12-10 23:00 | Light copies of all cases (logs and postProcessing, no meshes or geometry, 1.1 GB) copied to the dev box (`cases/r1_light/`, not committed) for analysis. Re-running `evaluate` on them gives every recorded tuning score unchanged. Analysis found that c20's half-car DrivAer has almost no prism layers; see deviation 9. |
| 2026-12-10 23:37 | Layer test (deviation 9) generated at `c6f6a49` with the corrected study file and submitted as job 338085: case `test_r1_c20_c00layers_drivaer_notchback`, the c20 settings with every `layers.*` setting removed so the preset's layer settings apply (those c00 ran with). Background mesh and every non-layer snappy setting checked identical to the c20 budget case. Not part of the round's scoring. |
| 2026-12-11 00:19 | Layer test job 338085 completed (43 min, node `cpu-x3850x6-01`); result under deviation 9. |
| 2026-12-11 | The same combination (c20 with the preset's layer settings) generated at `c6f6a49` on the 10 tuning cases, as `test_r1_c20_c00layers_<benchmark>`, and submitted as jobs 338089–338098 (script `~/r1_layer_test_tuning.py` on the cluster). Checked against c20's own cases: blockMeshDict, fvSchemes and every non-layer snappy line identical; controlDict differs only where the convergence monitor set `stopAt writeNow` in c20's finished runs. A new combination, outside the round-1 scoring and ranking; its scores are to be computed with the round's fixed rule and reported beside c20, not inserted into the round-1 results. |
| 2026-12-11 | Jobs 338089–338098 all completed (8–30 min each). Scored on the cluster with the round's unchanged `score_search` beside c20 (`~/r1_layer_test_score.py`, output `~/r1_layer_test_score.json`); result under deviation 9. |
| 2026-12-11 | Held-back step: `generate search_fast_r1 --role heldback` for c20, c24 and c17 (the rule's tie band) at `c6f6a49` with the corrected study file; Tyrrell h/c 0.224 and 0.448 submitted as jobs 338196–338201 (c20 338196/338197, c24 338198/338199, c17 338200/338201). |
| 2026-12-11 | Round 2 drafted as `benchmarks/sensitivity/drafts/search_fast_r2.json` (not approved, not generated): 20 sampled combinations plus the preset, same ten tuning cases, gates and scoring as round 1, plus two budget gates proposed (budget run diverged; prism layers on under 50 % of the car's wall faces) that need evaluator code before it can run. |
| 2026-12-11 | The two budget gates implemented in `benchmarks/sensitivity.py` (optional `thresholds.budget_layer_coverage_min` and `budget_gate_diverged`, with tests; uncommitted). Re-evaluating round 1 on the light copies with the new code changes no round-1 verdict (the study has neither key). As an illustration only, applying them to round 1's data would put c20 out on layers (0.1 % of wall faces) and c24 out as diverged, leaving c00 as the only combination within budget; round 1 is not re-scored. The draft moved to `benchmarks/sensitivity/drafts/` so the study-validity test does not load it. |
| 2026-12-11 | Free-air Tyrrell drag checked (no cluster runs). No setup error found: the reference area, half-model doubling and force parts are shared with the ground cases, and the wall-resolved 8.4 M-cell benchmark run is also 55 % high. The drag excess grows with height (fine runs: +0.002 at h/c 0.112, +0.009 at 0.224 and 0.448, +0.016 in free air), and the reference C_D 0.0285 at C_L 0.69 is below the wing's induced-drag estimate (about 0.029) before skin friction (about 0.009 in the runs), so the reference looks too low. Whether the thesis applied tunnel-wall corrections could not be checked (the repository returned HTTP 403). Round 1 is not re-scored. The user chose to score this case on lift only in round 2: `"score": "lift"` added to the evaluator (with tests) and to the round-2 draft, the reason written into its decision text. Re-evaluating round 1 with the new code changes no score. |
| 2026-12-11 | Preview, not recorded: round 1's data scored with the round-2 rules (lift-only free-air Tyrrell, the two new budget gates). All ten combinations with a budget run are out (eight on cells or time, c24 diverged, c20 on layers); the rule would lead with c13 (14.67), which has no budget run; c00 15.74 passes. c20 with the preset's layers (jobs 338085 and 338089–338098) scores 14.42 under the same rules and passes every budget check. Because it was built after round 1's results it is not a round-1 outcome; the user chose to add it to round 2 as a fixed reference combination (`fixed_combos`, new in `benchmarks/sensitivity.py` with tests; name `r1c20L`), rerun with round 2's code. |
| 2026-12-11 | Held-back jobs 338196–338201 all completed (3.7–6.8 min each, all converged; five on `cpu-x3850x6-01`, 338201 on `cpu-sr850-01`). |
| 2026-12-11 08:48 | Round recorded on the cluster: `sensitivity.py evaluate search_fast_r1 --record` at `ba20676` (clean tree), results file copied back unchanged. Against the 2026-12-10 record no tuning score changed; the new record adds the budget runs (corrected half-model rule, deviation 8), the held-back runs and per-run layer coverage. Outcome and decision below. |

## Deviations and things a reader must know

1. **c01 Ahmed cases ran twice.** The first jobs (337315–337318) exited after 8 s: the
   generated `locationInMesh` sat on a cell face, a generator bug fixed in `e5beeca`.
   The four cases were regenerated with the fix and resubmitted (337340–337343, all
   completed). The failed attempts are kept in `cases/_failed_search_fast_r1/`. The
   retries are the runs scored; the settings of c01 did not change.

2. **Wave 1 ran without the invalid-cell guard; waves 2–3 ran with it.** The guard
   (`mesh_check.stop_on_invalid_cells`, added in `e5beeca` after wave 1 was generated)
   stops a job before the solver when `checkMesh` reports zero- or negative-volume
   cells. Checked on the cluster: 0/10 wave-1 run scripts per combination contain it,
   10/10 in waves 2–3. Scores are not affected: a mesh with such cells fails the
   "fatal mesh issue" gate whether the solver ran or not. Only the cost of such a run
   differs (a guarded run stops early).

3. **Queue priority changed on 15 wave-1 jobs** (337363, 337366–337372, 337374, 337376,
   337379–337383) to let an unrelated 32-core mesh check (job 337375) start first, at
   the user's request. This changes only when those jobs ran, not how.

4. **Meshes removed after the runs (2026-12-09).** To stay within the 100 GB home
   quota, every finished case had `constant/polyMesh/{points,faces,owner,neighbour,
   cellZones,faceZones,pointZones}` and `meshDiagnostics/processor*` deleted. Kept:
   all logs, `postProcessing`, `case_config.json`, `system/`, `constant/triSurface`,
   `constant/polyMesh/boundary` and `meshDiagnostics/first_layer.json`, which is
   everything the scoring reads. Checked on one case before the bulk removal: the
   fatal-issue list, layer table, mesh verdict and first-layer summary were identical
   before and after. A mesh can be rebuilt by regenerating the case (same settings,
   same code) and rerunning its mesh step.

5. **Two kinds of compute node.** Jobs ran on `cpu-sr850-01` (103 job logs at last
   count) and `cpu-x3850x6-01` (59). Wall time, and so core-hours, depends on the node.
   The decision rule uses core-hours only to break ties within 1.0 point; when it does,
   the write-up must say which node each tied run used (recorded per run in the
   results file, `runs[].provenance.node`).

6. **Code changed on `main` while the round was running (2026-12-09, `cf5c76c`..`81500d2`).**
   Two changes touch this study:
   - `f526bda` adds a fatal mesh issue, "checkMesh incomplete" (a `log.checkMesh` with
     no `End` line), which the "no fatal mesh issue" gate will apply. Checked on the
     cluster on 2026-12-09: all 276 round-1 `log.checkMesh` files present then have
     their `End` line, so the gate gives the same answer with or without this change.
   - `2f207ba`/`a28d962`/`81500d2` replace `flow.ground` with `flow.ground_mode` and
     change how a slip ground is meshed. All 310 tuning cases were generated before
     this, so no tuning run is affected. The budget (DrivAer) and held-back cases are
     not generated yet; if they are generated from the new code, the write-up must
     say so and show that their benchmark settings still mesh the same way.

   Later the same night (`747195e`..`c212849`):
   - `747195e` makes C_D and C_L average over the case's own `monitor.window` instead
     of a fixed 200 iterations, and judges the determinant, interpolation-weight,
     volume-ratio and aspect-ratio checks against the case's own snappy limits.
     Checked on 2026-12-10: all 310 round-1 case configs have `monitor.window` 200,
     so the scored coefficients are averaged exactly as before. The changed limits
     move the mesh verdict, not the fatal-issue list the gate uses.
   - The same commit combines every surface in a multi-surface `surfaceCheck` log.
     That can change `usable`, which the rule does not gate on.
   - `7b4540d` (2026-12-10 00:54, tag `v1.9.0`) is a version bump only. The tuning
     cases were generated by RapidFOAM 1.8.0 code; a results file written from now
     on records 1.9.0 as the evaluator's version.

7. **The divergence guard stopped three DrivAer budget runs falsely (c04, c25, c28).**
   It compares the latest force with 50 × the median of the last 50 iterations, with
   a 1 N floor. On the full car, lift swings through zero early in the run (c04:
   −1232 N at iteration 6, +147 N at 96), so its median was about 2 N, and −151 N at
   iteration 101 tripped it. Drag at the same time was steady near 900–1000 N and the
   residuals were normal (U about 3e-4, p about 2e-2). The tuning cases are not
   affected the same way: c21's stop was on drag (−3565 N against 34.9 N), a real
   divergence. The rule does not gate DrivAer forces, and every stopped run was over
   the cell budget already, so the budget verdicts do not depend on it; but the
   stopped runs' solve hours are understated (about 100 of 800–1200 iterations).
   Fixed on 2026-12-10 (uncommitted at the time of writing): lift is floored at 25 %
   of the drag median. The fix does not change the c21 verdict (a drag trip) and
   applies only to cases generated after it; the round-1 cases keep the guard they
   ran with.

8. **The wall-time check used full-model hours; corrected to a half-car budget case.**
   The rule halved the full model's cells to compare with the half-car budget but
   did not halve its hours, so the 1 h check was about twice as strict as the
   half-car budget it stands for. On 2026-12-10, after the first five budget runs,
   the user chose to correct this: the budget case is now DrivAer as a half model
   (`-y` symmetry at y = 0, forces doubled; `corrections` in the study file).
   - The correction is applied to every budget verdict: the five leaders already run
     on the full model (c04, c25, c27, c16, c28) are rerun as half models, and the
     next five in the ranking (c09, c26, c20, c30, c24) plus the shipped preset
     (c00, as a check) run the same way — 11 half-car runs.
   - On their full-model numbers converted to half-car terms, none of the first five
     verdicts changes (four over 5 M cells, c27 about 1.1 h), so the correction does
     not favour a combination that had already been judged.
   - The half model uses RapidFOAM's normal half-model domain (lateral extent 3 car
     half-widths, y 0 to 4.06 m), which is narrower than half of the full-model
     domain (7.10 m). It measures what a user's own half-car case costs.
   - The full-model cases are kept in `cases/_fullmodel_budget_search_fast_r1/`;
     their numbers stay in this log as first measured.

9. **c20's DrivAer budget mesh lost its prism layers.** Found in the analysis of
   2026-12-10, after scoring; it changes no score or verdict, because the rule has no
   layer gate and a gate is not added after the results. Evidence, all from
   `log.snappyHexMesh.layering` of job 338031:
   - The final layer table gives `drivaer_body` 0.004 of its 3 target layers
     (0.12 % of the target thickness), and `drivaer_wheels` and `ground` none.
   - Extrusion fell every iteration, from 74 % of the 190 498 wall faces at
     iteration 1 to 48 %, 7.5 % (iteration 10), 1.9 % (20) and 0.1 % at the end
     (iteration 48). Iteration 1 found 102 101 illegal faces (concave, zero area or
     negative pyramid volume); from iteration 7, 50–900 cells a pass also failed
     `minDeterminant 0.001`, so the removal never stopped.
   - The other ten half-car DrivAer runs kept layers on 54–79 % of the car (c24, the
     closest setting, 75 %, its errors settling at about 44 cells a pass), and c20's
     own tuning cases 92–99 %.
   - Likely cause: c20 has the thinnest layer stack of the round (y+ 30, 3 layers,
     expansion 1.2: 0.65 mm first cell, 2.4 mm stack) on 10–21 mm surface cells
     (level 3–4), a stack about a quarter of the cell; on the DrivAer's defective
     surface (deviation 8 notes skewness 6.2–11 on every DrivAer mesh) those thin
     cells fail the quality checks. c00 has a 7.3 mm stack (about half its cell),
     c24 18 mm.
   - Consequences: c20's budget numbers (1.04 M cells, 0.39 h) are for a mesh
     without layers; snappy's own "ideal layer addition" count is 1.60 M cells,
     still inside the 3–5 M budget, wall time not measured. It weighs against c20
     as the `fast` preset for a car, and it is noted for round 2, whose rule should
     gate layer coverage on the budget case before it runs.
   - `meshDiagnostics/first_layer.json` for this case counts 9 258 wall faces
     against snappy's 176 378 (body + wheels); its 2 % coverage agrees with snappy,
     but the face count looks wrong and is to be checked.
   - Test: job 338085 (timeline) runs c20 with the preset's layer settings, to see
     whether a thicker stack alone keeps the layers on this mesh.
   - Result (job 338085, 2026-12-11, evaluated with `evaluate_benchmark`, not part of
     the round's scoring): layers kept on 73 % of the car's wall faces (snappy's
     extrusion 90 % at iteration 1, 75 % at iteration 10, 73 % at the end); body 2.72
     and wheels 1.31 of 5 target layers on average. 1.47 M cells against c20's 1.04 M
     (snappy's ideal count 1.93 M); 0.63 h mesh + solve on 32 cores, on the older
     node type (c20's 0.39 h ran on the faster `cpu-sr850-01`). Completed all 1200
     iterations, drag settled (±0.4 %), lift still moving (±4.7 %). C_D 0.289 against
     c20's 0.296 and the reference 0.255; DrivAer forces are not scored (skewness
     6.28, the STL defect, unchanged). So a thicker stack alone keeps the layers on
     this mesh, and c20's mesh with the preset's layers stays well inside the fast
     budget (1.47 M cells, under 1 h).
   - Tuning cases (jobs 338089–338098, same rule, not entered in the round-1
     results): c20 with the preset's layers scores 17.02 against c20's 15.46
     (family means: Ahmed 19.57 vs 19.16, Tyrrell 31.43 vs 28.53, Zerihan 16.62 vs
     14.10, Windsor 0.44 vs 0.04), 57.3 tuning core-hours against 47.5, largest mesh
     1.69 M cells. Worse on every family, most on the wings (Tyrrell free-stream drag
     error +77 % against +62 %); layer coverage on the tuning cases was high for both
     (95–100 %). So on these cases the thin y+ 30 stack is what makes c20 accurate,
     and the thicker stack that survives on the DrivAer costs 1.6 points: c20 is
     accurate where its layers hold and loses them on the car. Still better than the
     shipped preset c00 (18.62).

## Outcome and decision (2026-12-11)

**What the rule gives** (results file, recorded 2026-12-11):

- Leader **c24** (16.05, 37.4 tuning core-hours), within 1.0 point: c17 (16.29) and c20
  (15.46); c20 scores lowest but c24 wins the tie on cost. c24's budget run is within
  budget (`leader_budget_checked` true).
- All seven combinations scoring below c20 (c04, c25, c27, c16, c28, c09, c26) are out on
  the budget, on cells, wall time or both; so is c30.
- Held-back (Tyrrell h/c 0.224 and 0.448, limit tuning score + 5 points):

  | Combo | Tuning | Held-back | Limit | Flag |
  | :--- | :--- | :--- | :--- | :--- |
  | c20 | 15.46 | 21.99 | 20.46 | **flagged** |
  | c24 | 16.05 | 20.22 | 21.05 | no |
  | c17 | 16.29 | 13.84 | 21.29 | no |

  C_L at h/c 0.224 (reference 1.19): c20 0.969 (−19 %), c24 1.073 (−10 %), c17 1.176
  (−1 %); at 0.448 (reference 0.91): 0.790, 0.880, 0.859. Drag is over-predicted by
  30–58 % in all six.
- c17 had no budget run (it was outside the leader's cost tie-break, so the rule did not
  require one).

**Note on the held-back flag.** The rule compares a wing-only held-back score with the
all-family tuning score. Against its own Tyrrell tuning family (28.53), c20's held-back
score (21.99) is better, not worse. The rule is fixed, so the flag stands as recorded;
this is a reader's note, not a change.

**Decision (engineering judgement, recorded with the user's agreement):**

1. **No preset ships from round 1.** The shipped `fast` preset (c00) stays. This matches
   the rule's own statement that round 1 narrows the space and does not ship a preset.
2. **c24 is the rule's result and is reported as such.** It is not shipped either: its
   car run diverged (gated in round 2, not in round 1), and its round-1 score depends on
   the free-air Tyrrell drag that round 2 no longer scores.
3. **c20 is no longer carried forward as round 1's candidate** (the earlier judgement
   in deviation 9): it lost its prism layers on the car and is flagged on held-back,
   under-predicting near-ground wing lift by 13–19 %.
4. **c17 is noted as the most consistent on the wings** (held-back better than tuning),
   with an unchecked budget.
5. **Round 2 keeps `r1c20L`** (c20's mesh with the preset's layers) as its fixed
   reference combination. It shares c20's mesh, so it may share the weak near-ground
   lift; round 2's held-back cases test it under the same rule as every other
   combination.

## Provenance recorded in the results file

From 2026-12-09 `sensitivity.py evaluate` writes, per run, `provenance`: SLURM job id
(and every job id if a case ran more than once), node, cores, start and end time,
elapsed hours and the OpenFOAM build string; and for the whole file the code commit
(and whether the tree had uncommitted changes), RapidFOAM version, Python version,
host and cases folder of the evaluation.
