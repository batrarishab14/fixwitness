# Compile precheck (11 Dec 2026, one run, untuned)

Question: of >=10 public dbt projects from 2024 or later, how many compile and run on DuckDB with their own seeds?

Selection rule (fixed after listing the candidates but before running dbt; the `tests/fixtures/include` exclusion was chosen after seeing that two of the first projects were tool fixtures): GitHub search (`topic:dbt`, `dbt duckdb`, `dbt project seeds models`; created >= 2024-01-01,
pushed >= 2025, not fork, not archived, size < 150 MB), union, ranked by stars; shallow clone of the top 80; each repo's first
`dbt_project.yml` with >= 3 model .sql files, skipping paths under `tests/`, `fixtures/` or `include/`; the first 12 by stars are run,
in that order, **no repo skipped after seeing a result**. Candidate list: `candidates_ranked.txt`. Driver: `precheck.py`.

Setup: dbt-core 1.10.13, dbt-duckdb 1.10.0 (duckdb 2.0.1), python 3.12; profile written per project (DuckDB file, 1 thread). Steps:
`dbt deps` (if packages.yml), `dbt compile`, `dbt seed`, `dbt run`. Pass = compile, seed and run all succeed.

**Result: 7/12 compile, 1/12 run end to end.** Pass line was 8 of 10: **not met** (1/12).

| # | repo | stars | models | deps | compile | seed | run | note |
|---|---|---|---|---|---|---|---|---|
| 1 | dbt-labs/dbt-charts | 612 | 4 | n/a | ok | ok | FAIL | models read raw tables the repo never creates |
| 2 | Toloka/dbt-af | 168 | 12 | n/a | ok | ok | FAIL | python model needs numpy (not installed)  |
| 3 | schumannx/full-stack-data-engineering | 154 | 4 | FAIL | - | - | - | hub package (hub.getdbt.com blocked in this sandbox) |
| 4 | docglow/docglow | 154 | 83 | n/a | ok | ok | FAIL | 47 models read missing raw sources (zendesk) |
| 5 | josephmachado/data_engineering_for_beginners_code | 142 | 12 | n/a | ok | ok | FAIL | 5 models read missing raw sources |
| 6 | godatadriven/dbt-bouncer | 140 | 14 | FAIL | - | - | - | hub package (blocked) |
| 7 | Snowflake-Labs/data-eng-bench | 88 | 2355 | FAIL | - | - | - | hub package (blocked); Snowflake project |
| 8 | rezer-bleede/dbt-Workbench | 76 | 8 | n/a | ok | ok | ok | passes |
| 9 | raw-labs/mxcp | 68 | 3 | n/a | ok | ok | FAIL | models read missing raw/external data |
| 10 | ManuelGuerra1987/data-engineering-zoomcamp-notes | 60 | 5 | FAIL | - | - | - | hub package (blocked) |
| 11 | tsffarias/LiftOff_Data | 60 | 13 | FAIL | - | - | - | hub package (blocked) |
| 12 | taovietducofficial/ITLR-Fullstack-Recommender-RAG | 59 | 4 | n/a | ok | ok | FAIL | models read tables from schema `gold`/raw not created |

What this says: the failure is mostly not old-dbt syntax (the 9 Dec adapter_macro problem did NOT repeat: every project that could
resolve its packages compiled). It is (a) `hub.getdbt.com` packages, which this sandbox's network blocks (4/12; not tried via other
hosts), and (b) models that read raw source tables the repo does not ship (dbt expects an upstream loader), so `dbt run` fails.
Only seeds the repo ships are loaded. A "downstream impact" check on real projects therefore needs either project-supplied raw data or
fixwitness-generated inputs for sources, not a plain dbt run.
Caveats: 12 projects are mostly small demo/tutorial/tool-example projects; hub-blocked ones might compile with network access.
