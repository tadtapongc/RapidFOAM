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

## Timeline

| Date (UTC+07) | Event |
| :--- | :--- |
| 2026-12-13 | User's choices before drafting: search as large as needed for the best preset (20 sampled combinations plus the preset, as in `search_fast_r2`); cases in the escience project space, not the home directory; end time fixed at 2500 (Ahmed 35° 4500), not searched. |
| 2026-12-13 | Draft written (seed 20261213, 20 samples, `include_preset` true), checked with `check_search` (no problems). Estimated cost 13,000–14,000 core-hours, about 4–5 days at the 192-core limit; `standard` cell counts had been measured only on Ahmed, Tyrrell and DrivAer. Approved by the user and frozen; moved to `benchmarks/sensitivity/search_standard_r1.json`. |
| 2026-12-13 | 210 tuning cases (c00–c20 × 10 benchmarks) generated on the cluster at commit `debd7b6` plus the study file copied in by scp (not yet committed; md5 `14eaf377c6b4f3324ae2c451528db4e6`), with `--role tuning --cases-root /work/project/escience/tadtapongc/RapidFOAM-cases/search_standard_r1`. No errors in the log. Checked: every `run.sh` has 24 h walltime and the planned core count (Tyrrell h0112 16, Windsor 64, the rest 32); `endTime` 2500, Ahmed 35° 4500; each combo's layer count and `div(phi,U)` match the plan on Ahmed 25°. |
| 2026-12-13 | All 210 case folders symlinked into the cluster checkout's `cases/` so the Web Studio lists them (its listing finds all 210, status Generated; the full listing of 458 cases took 19 s). Deleting a case from the Studio removes only the link. No jobs submitted yet. |
| 2026-12-13 13:28 | User approved submission. Throttled submitter `~/search_submit.sh` started (pid 13544, at most 20 of this study's jobs queued, combos c00–c20 in order; job IDs in `~/search_submit_search_standard_r1.log`), first job 338611. At 13:30, 3 jobs were running (80 cores) and the rest were waiting with reason Priority/Resources: the cluster was busy. |

## Deviations and things a reader must know

None yet.
