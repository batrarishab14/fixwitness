# Launch gate: real cases on someone else's public code (measured 8 Dec 2026)

**Honest result: 1 real case found, not 3.** All runs: one run, untuned, `fixwitness version-diff` (same code, two pinned environments, generated inputs). Read-only on public code. No upstream contact.

## Case 1 (found): dbt-utils `get_url_host` changes under DuckDB 1.1.3 -> 1.2.2
- Code: SQL rendered from the public dbt-utils macro (`cases/u20_get_url_host.py`, source commit https://github.com/dbt-labs/dbt-utils/commit/296de1f). The schema wrapper is ours, the SQL is not.
- Minimal input: one row, `u = NULL`.
- Output: DuckDB 1.1.3 returns `''`; DuckDB 1.2.2 returns `NULL`. Cause: `split_part(NULL, ...)` changed.
- Replay: `python benchmark/launch_cases/run.py L2` (builds both venvs with uv). Direct check: `uv run --no-project --with duckdb==1.1.3 python -c "import duckdb;print(duckdb.sql(\"select split_part(NULL::VARCHAR,'-',1)\").fetchall())"` gives `[('',)]`; with `duckdb==1.2.2` gives `[(None,)]`.
- Duplicate check (GitHub search, 8 Dec): **FIXED / known upstream.** duckdb issue #14833 "split_part does not return null when first input is null" (closed) and PR #14875 "Fix #14833: split_part follow pg". So this is a real, user-visible silent change that DuckDB made on purpose; not a new bug. Release-note text not read directly (API access to that repo is blocked here).

## What else was run and found nothing silent
| run | bumps | cases | different (silent) | other |
|---|---|---|---|---|
| 18 public dbt-utils/dbt-expectations macros (single-table) x 6 DuckDB bumps (1.0.0 -> 2.0.1) | 6 | 108 | 1 (Case 1) | 2 representation (NaN vs NULL), 105 same, 0 errors |
| 16 pyjanitor 0.31.0 public API calls x pandas 2.2.3 -> 2.3.3 -> 3.0.5 -> 3.1.2 | 3 | 48 | 0 | 6 representation (NaN vs None, pandas 3 str dtype), 1 crash-after (`currency_column_to_numeric` on pandas 3.0.5, loud), 41 same |
| Our 32-function battery on newest bumps: pandas 2.3.3 -> 3.0.5 -> 3.1.2, Polars 1.30 -> 2.0 -> 2.2, DuckDB 1.4.5 -> 1.5.6 -> 2.0.1 | 6 | 64 | 0 | 9 representation, rest same |

Earlier results (`benchmark/upgrade_bumps/RESULTS.md`): pandas 1.0.3 -> 1.5.3 NaN group keys (documented, pandas #33200) and DuckDB 0.7.1 -> 0.8.0 integer division (documented). Those use our own battery functions, so they do not count as someone else's code.

## Caveats
- Cases are chosen by us (same-author), wrappers and schemas are ours. Untuned, but not an outside-written benchmark.
- Representation-only rows (NaN vs NULL) are not counted as value changes.
- Polars 2.x and pandas 3.x showed no silent value change on these operations; that says little about untested operations.
- Not run: dbt-core upgrades, Postgres, anything needing a warehouse account. Whole-project real repos with their own models were not tried.

## Whole public dbt project: dbt-labs/jaffle_shop_duckdb (read-only clone, 8 Dec 2026)
Command: `fixwitness check . --dbt-upgrade "<old pins>" "<new pins>"` inside a copy of the project, one run each.
| bump | result |
|---|---|
| dbt-core 1.10.20 + dbt-duckdb 1.10.1, DuckDB 1.1.3 -> 1.2.2 | PASS, same output on 212 inputs |
| same, DuckDB 1.2.2 -> 1.4.5 | PASS, 212 inputs |
| same, DuckDB 1.4.5 -> 2.0.1 | PASS, 212 inputs |
| dbt 1.10.20/1.10.1 -> 1.12.5/1.11.1 | PASS, 212 inputs |
| dbt 1.8.9 -> 1.10.20, dbt 1.7.19 -> 1.8.9 | could not build: project uses newer test syntax, old dbt rejects it (loud, not a result) |
No silent change. The project has 3 models and does not touch NULL string splitting, so this says little. Two of the newest-project runs also first hit a tool env race (parallel venv builds); re-run alone it passed.
**Total after solid effort: 1 real case (FIXED upstream), not 3.**

## feature-engine 1.9.3 (public package, 16 transformers) x pandas 2.2.3 -> 2.3.3 -> 3.0.5 -> 3.1.2
48 rows, one run, untuned: 48 same, 0 different. (`run_fe.py`, `fe/`). The first parallel run hit venv-build races; re-run serially.
## Not done
Large public dbt projects (GitLab, Mattermost) need Snowflake/other warehouses and private data; Polars-based public repos were not found with usable single-function pipelines in the time spent. jaffle-shop-classic is the same shape as jaffle_shop_duckdb and was not run.
**Total: 1 real case (FIXED upstream) of the 3 needed.**

## Incident-report search (public issue titles, 8 Dec 2026)
GitHub search found candidate reports (duckdb #22532 corr/regr_slope NaN vs NULL in 1.5.2, duckdb #14414 str_split('') result). Issue bodies are not readable from this environment (API access to those repos is blocked), so cases were written from titles only.
- #22532: `corr`/`regr_slope` on zero-variance input return NaN on 1.3.2, 1.4.5, 1.5.0, 1.5.1, 1.5.2 and 1.5.6 alike (checked directly). **Did not replay**; not a case.
- #14414 `str_split`: no difference found by version-diff across 1.0.0 -> 1.5.6 (4 bump pairs). **Did not replay.**
Files: `incidents/`, `run_incidents.py`. Replayable total unchanged: **1 of 3**.

## Owner-pasted public reports, replayed (8 Dec 2026, one run, untuned)
Reports are written by outsiders. The wrapper functions are ours; for polars #31401 the expressions are the reporter's own.
| # | report | replay | fixwitness result | verdict |
|---|---|---|---|---|
| 1 | pola-rs/polars#31401 `map_elements` without `return_dtype` returns all nulls (regression in 1.36) | `incidents/polars_map_elements.py`, Polars 1.35.2 vs 1.36.1 and vs 2.2.0 | **Caught with generated inputs (no sample).** Input `name=" "`: before `" "`, after `null` | **DUPLICATE** (open, fix PR #31448 in review). Silent change, real, known |
| 2 | duckdb/duckdb#29761 round(DOUBLE, n) differs 1.5.6 vs 2.0.1 (reporter's repro sent by email, not public) | `incidents/round_double.py` and `duck_round_halfway.py`, DuckDB 1.5.6 vs 2.0.1 | `round(2.675, 2)`: 1.5.6 gives 2.68, 2.0.1 gives 2.67. **Not found by generated inputs alone; found with a sample of 8 realistic prices** | **DUPLICATE (probable)** of #29761; related #29811 and PR #29843 (halfway at 2^52, open), PR #28306 "round halfway cases away from zero without std::round" (closed). Whether this is the reporter's exact case is **UNSURE** |
| 3 | duckdb#29811 halfway at 2^52 | same file, with 2^52-scale sample values | no difference between 1.5.6 and 2.0.1 on those values | **UNSURE / did not replay** from the title |
| 4 | pandas#63920 groupby `observed=False` NaN categorical keys | own probes from the title, 2.3.3 vs 3.0.0 | only NaN printing differences (str vs float repr); the reported bug did not replay | **UNSURE / did not replay**; reporter says fixed by PR #63961, not verified |
| 5 | duckdb #28846 printf `%#.0f` | direct check | `'0..'` on 1.5.6 and 2.0.1 alike; not a version change | not a case |
| 6 | duckdb #29562, #28131, #29512; polars #30823, #28941, #28617, #30299; pandas #63889, #69037, #71159 | direct probes from titles | no difference between versions in my probes (pandas 3.0 differs for `ffill(axis=1, inplace=True)` but that was not checked against #71159 further) | **UNSURE / did not replay** |

**Gate count: 2 real, replayable, outside-written silent changes (polars #31401, duckdb round 2.675), plus the earlier dbt-utils case (FIXED upstream). All 3 are already known upstream; none is a NEW bug.** Caveat: counts depend on whether "already known" cases satisfy the gate.
