# Product mesh-tuning batch tooling

Scripts used for the 2026-12-20 product-focused mesh research (owner-approved product tuning,
separate from the pre-registered mesh-setting study plan in
`benchmarks/sensitivity/notes/mesh_setting_from_zero.md`). Results summary and decisions:
`benchmarks/sensitivity/notes/product_mesh_tuning_2026-12-20.md`; evaluation reports:
`benchmarks/sensitivity/spaces/product_*_evaluation_2026-12-20.json`.

| File | Purpose |
| :--- | :--- |
| `product_research_batch.py` | Batches `autogap` (24), `layer_screen` (90), `followup` (110): specs, generate, verify, evaluate. |
| `product_validation_batch.py` | 29-case held-back validation batch (`validation`): base / `fa60_mtr1` / `fa60_mtr1_dei0` on 6 held-back geometries + `fa60_mtr1_dei0` on the 11 decision geometries. |
| `product_forces_batch.py` | 6-solve force validation (`forces`): base vs `fa60_mtr1`, fixed 1,600 iterations on 3 geometries. |
| `product_tuning_batch.py` | Round-2 tuning screen on the remaining failures + wing/team guard geometries. |
| `product_step7_batch.py` | Relaxed rev-15 Stage 1 (`--part step7`: 20 solves, 4 scheme/wall-function arms × 5 core geoms; `--part step8 --arm ARM`: 6 solves on remaining decision geoms; plus `summarize`). |
| `product_stage3_batch.py` | Relaxed rev-15 Stage 3: `design`, then `--part screen` (48 EV car meshes), `extend` and `--part screen2` (32 more), `select`, `--part solve` (24 points × 5 core geoms). |
| `submit_product_batch.py` | Parameterized idempotent `sbatch` submitter (`--prefix`, `--user`, `--since`). |
| `submit_product*.py`, `submit_product.sh` | Earlier 2026-12-20 idempotent `sbatch` submission helpers (date/account fixed to that session). |

Typical usage on the cluster (from the directory holding these scripts):

```bash
python3 product_research_batch.py specs    --repo ~/Rapidamente/cfd/RapidFOAM --batch followup --out MANIFEST.json
python3 product_research_batch.py generate --repo ~/Rapidamente/cfd/RapidFOAM --profile PROFILE.json --batch followup --cases-root CASES_ROOT
python3 product_research_batch.py verify   --repo ~/Rapidamente/cfd/RapidFOAM --batch followup --cases-root CASES_ROOT
python3 product_research_batch.py evaluate --repo ~/Rapidamente/cfd/RapidFOAM --batch followup --cases-root CASES_ROOT --out EVAL.json
```

`product_validation_batch.py`, `product_forces_batch.py` and `product_tuning_batch.py` take the
same `generate` / `verify` / `evaluate` subcommands (plus `specs` for validation/tuning) without
`--batch`. Cases are mesh-only point-A resolution at the product budgets (snap 300/20/20, layers
15/75) except `product_forces_batch.py`, which runs full solves.
