# Real dbt diffs: run 1 (19 Dec 2026, UNTUNED on the 50, one run)

Set: 50 real merged commits that change 1-3 model .sql files, from 17 public dbt repos (Fivetran packages, dbt-project-evaluator, dbt_artifacts,
dbt-data-reliability, jaffle-shop, transfermarkt-datasets). Selection: `mine_candidates.py` + `freeze_selection.py`, frozen before any run
(`cases.csv`, sha256 in `cases.sha256`). Written/selected by us (same-author caveat); commit labels not yet reviewed.
Harness: `dbt_compile.py` (real dbt-core 1.12.8 + dbt-duckdb 1.12.0: deps from local clones, `dbt seed`, `dbt docs generate`, fallback `dbt compile`),
`run_real.py` (fixwitness dbt-impact with `--catalog`, 50 inputs, seed 1337, 300 s cap). Per-case JSON in `run1_results/`.
Before run 1 the harness was fixed on D13, D16, D32 (smoke runs), so those three are not clean.

| Outcome | Cases |
|---|---|
| Definite verdict (PASS or FAIL) | **1 / 50** (D25 FAIL, not yet label-checked) |
| NOT_DEFINITE: dbt could not compile one or both commits | 29 (25 both sides, 4 one side) |
| NOT_DEFINITE: NEEDS_SCHEMA (unqualified column, inlined models) | 17 |
| NOT_DEFINITE: dbt-impact timeout (wide Stripe schema) | 2 |
| NOT_DEFINITE: models nested deeper than 6 | 1 |

Bar from PLAN_v4: 20/50 definite with 0 wrong; 10-19 = partial claim. Run 1 is far below it (1/50).
Top blockers: (1) dbt compile of old commits/packages on DuckDB (missing nodes when vars disable models, tests needing dbt_expectations,
on-run-end hooks, non-DuckDB SQL such as to_date); (2) schema for inlined intermediate models (inference cannot qualify columns);
(3) wide source tables make each check take over 5 minutes.
Any rerun after fixes is TUNED on these 50.
