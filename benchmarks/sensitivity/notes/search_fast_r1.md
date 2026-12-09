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

## Provenance recorded in the results file

From 2026-12-09 `sensitivity.py evaluate` writes, per run, `provenance`: SLURM job id
(and every job id if a case ran more than once), node, cores, start and end time,
elapsed hours and the OpenFOAM build string; and for the whole file the code commit
(and whether the tree had uncommitted changes), RapidFOAM version, Python version,
host and cases folder of the evaluation.
