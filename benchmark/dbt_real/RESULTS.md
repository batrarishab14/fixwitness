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

## Run 2 (19 Dec, TUNED on these 50) and scoring rules
Harness changes after run 1 (looking at its failures): run the models before `docs generate` (macros such as get_column_values need upstream
relations), exclude tests from compile, add dbt_date and dbt_expectations. Fixwitness code unchanged since run 1 except `--catalog`.
Results in `run2_tuned_results/`; `score.py` prints both rules.

| | Run 1 (untuned) | Run 2 (tuned) |
|---|---|---|
| Definite, rule v1 (any 'edited' model DIFFERS = FAIL) | 1 (D25 FAIL) | 6 (1 PASS, 5 FAIL) |
| Definite, rule v2 (only models of the commit's own files) | 0 | 4 (D02, D19, D50 PASS; D14 FAIL) |
| dbt compile failed | 29 | 17 |
| NEEDS_SCHEMA | 17 | 22 |
| timeout / TOO_DEEP / no edited model compared | 3 / 1 / 0 | 2 / 1 / 2 |

Rule v2 was written after seeing run 2: under v1, four of the six FAILs (D19, D25, D35, D50) are not about the commit's files (graph-derived
`int_all_graph_resources` and integration seed changes differ between the two builds), so v1 has 4 wrong definite verdicts and v2 is the honest
rule. v2 definite verdicts are not yet label-checked (D02, D19, D50 PASS look consistent with their commit messages; D14 FAIL changes output column names).
Bar: 20/50 with 0 wrong. Best honest number today: 4/50 (tuned, v2, same-author set, unlabelled).
