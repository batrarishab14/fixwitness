# Bug hunt on dbt-utils and sqlglot, 7 Dec 2026

Private report. Nothing was filed and nobody was contacted. Every number below comes from a command in this folder.

## Method and limits

- dbt-utils: cloned `dbt-labs/dbt-utils` (main 667bd8d, 3 Dec 2026, plus tags 1.1.1, 1.3.3, 1.4.2). Macros compiled and run with dbt-core 1.12.8 + dbt-duckdb 1.11.1 on DuckDB 2.0.1. Results compared against a Python or hand-written oracle, and across the four versions (output identical for every macro tried on all four).
- sqlglot 30.38.0: 171 DuckDB expressions run in DuckDB, transpiled to SQLite, run in SQLite, compared (`sqlglot_duck_to_sqlite.py`, output in `sqlglot_duck_to_sqlite_output.txt`).
- Not run: Snowflake, BigQuery, Postgres, Redshift, Databricks. No result here says anything about them. dbt-utils macros that dispatch to an adapter-specific version (for example `deduplicate` on Snowflake) were not exercised, only the `default__` versions that DuckDB uses.
- Duplicate check: GitHub issue search by title only (bodies and comments of other repos cannot be read from this session). "No match" means no title match, not "nobody reported it".
- fixwitness itself was not the finder here; I wrote the oracle checks by hand. The repo's `sql-equiv` and `version-diff` modes were not used for these findings (version-diff in this repo takes pandas/Polars functions, not dbt macros). That is a gap, listed at the end.

## Ranked findings

| # | Project | Finding | Status | Duplicate? | Value |
|---|---|---|---|---|---|
| 1 | dbt-utils | `generate_surrogate_key`: different inputs give the same key because the separator `-` can appear inside values | Confirmed on DuckDB, main and 3 tags | No title match (related feature requests #1015, #1128) | Medium: silent key collision, simple fix idea (escape or length-prefix) |
| 2 | dbt-utils | `get_url_parameter` matches the parameter name inside other names and inside values, and keeps `#fragment` | Confirmed on DuckDB, main | Same class as #884 (closed) and #1014 (open) | Medium: #884 is closed yet still reproduces on main |
| 3 | dbt-utils | `get_url_path` returns the host when the URL has no path; keeps `#fragment`; `get_url_host` keeps port and `user:pw@` | Confirmed on DuckDB, main | #95, #96 closed (old, title only) | Low to medium; port and userinfo may be "by design" |
| 4 | dbt-utils | `deduplicate` (`default__`) silently drops every row that has a NULL in any column (NATURAL JOIN) | Confirmed on DuckDB, main and 3 tags | Known: #621, #749, #713, #814, #824 (all closed) | Low novelty. Adapters with their own version were fixed; adapters on `default__` (DuckDB, SQLite and others) still lose rows |
| 5 | dbt-utils | `date_spine` with start = end fails with `upper bound must be positive` from `get_powers_of_two` | Confirmed, all 4 versions | No title match | Low: loud error, message does not name the cause |
| 6 | sqlglot | DuckDB `DATE_DIFF('month'/'year', ...)` to SQLite becomes days/30.0 or days/365.0 truncated: gives 0 where DuckDB gives 1 | Confirmed on 30.38.0 | Related: #8963 (closed, days boundary), month/year not found by title | Low to medium |
| 7 | sqlglot | Other silent DuckDB→SQLite differences (round-half, `ROUND(x, -2)`, `STRFTIME('%A')` returns NULL) | Confirmed | Mostly the same class as closed #8853, #9159, #9226, #9271. Treat as known | Not worth filing |

## Repros (all verified by running)

### 1. generate_surrogate_key collision

`dbt_utils/repro_surrogate_key.sql`: `['a-', '-b']` and `['a', '--b']` both concatenate to `a---b`, so both give `78846460b65a12f8693a492a567c562e`. Same code on 1.1.1 to main (`default__generate_surrogate_key` joins with `'-'`). Likely answer from maintainers: known limitation of a delimiter hash. Honest framing: low probability of real data hitting it, but the macro is sold as a unique key.

Paste-ready draft:
> `generate_surrogate_key(['a-', '-b'])` and `generate_surrogate_key(['a', '--b'])` return the same hash because fields are joined with `'-'` and values can contain `'-'`. Reproduced with dbt-core 1.12.8, dbt-duckdb 1.11.1, dbt-utils main (667bd8d). Both give 78846460b65a12f8693a492a567c562e. Suggest including the field length or escaping the separator, or documenting the limitation.

### 2. get_url_parameter (run `dbt_utils/models/urls.sql`, results in `dbt_utils/output_main_667bd8d.txt`)

- `https://e.com/?x=1&yy=2`, parameter `y`: returns `2` (should be NULL).
- `https://e.com/?zx=1&x=2`, parameter `x`: returns `1` (should be `2`).
- `https://e.com/?q=a=b`, parameter `a`: returns `b` (should be NULL).
- `https://e.com/path?y=2#f`, parameter `y`: returns `2#f`.

Cause: macro splits on the text `y=` with no check that it starts after `?` or `&`.

### 3. get_url_path / get_url_host (same model)

- `http://example.com` path returns `example.com` (expected empty).
- `https://example.com/p#frag` path returns `p#frag`.
- host of `https://example.com:8080/p` is `example.com:8080`; of `https://user:pw@example.com/p` is `user:pw@example.com`.
- `HTTPS://Example.com/A`: host `HTTPS:` (scheme match is case-sensitive).

### 4. deduplicate

`dbt_utils/repro_null_dedup.sql`: expected 3 rows (ids 1, 2, 3), got 2 (ids 1 and 3). Any version, `default__` path. Already reported in several closed issues (#621 titled "Default implementation of `deduplicate` is not null-safe"). Not worth a new issue; a PR making `default__` null-safe (use `row_number` plus a unique key instead of NATURAL JOIN) would be the contribution, but #824 suggests maintainers wanted to deprecate that path instead.

### 5. date_spine start = end

`date_spine('day', cast('2024-03-02' as date), cast('2024-03-02' as date))` fails at compile time with `upper bound must be positive` in `default__get_powers_of_two`. Behaviour identical on 1.1.1, 1.3.3, 1.4.2, main.

### 6. sqlglot month/year DATE_DIFF

`sqlglot.transpile("SELECT DATE_DIFF('month', DATE '2024-01-31', DATE '2024-02-29')", read="duckdb", write="sqlite")` gives `CAST((JULIANDAY(DATE('2024-02-29')) - JULIANDAY(DATE('2024-01-31'))) / 30.0 AS INTEGER)`. DuckDB returns 1, SQLite returns 0. For years: `DATE_DIFF('year', DATE '2023-12-31', DATE '2024-01-01')` is 1 in DuckDB and 0 in SQLite. The closed issue #8963 covers day boundaries; I did not find a title for month/year.

## Postgres cross-check (added after the first run)

Local Postgres 16 + dbt-postgres, same dbt-utils main (667bd8d), same models (`dbt_utils/models/urls.sql`, `misc.sql`, first probe in `macros_m1.sql.txt`):

- All 20 URL rows give identical host, path and 5 parameter results on Postgres and DuckDB. So findings 2 and 3 are not DuckDB-only: they reproduce on a second engine.
- `generate_surrogate_key(['a-','-b'])` = `generate_surrogate_key(['a','--b'])` = `78846460b65a12f8693a492a567c562e` on Postgres too (finding 1).
- `deduplicate` on Postgres returns all 3 ids (it uses `DISTINCT ON`), so finding 4 is specific to adapters on `default__` (DuckDB here).
- `haversine_distance(0,0,0,1,'km')` returns 0 on Postgres (integer division) and 111.26 on DuckDB. The macro comment says arguments must be float, and with float arguments both give 111.25768414660439, so this is user error by the docs, not a finding.
- Postgres 16 and dbt-postgres only; no Snowflake/BigQuery.

## Checked and fine (no difference on any of the 4 versions)

`safe_divide`, `safe_add`, `safe_subtract`, `width_bucket` (including edges 0, 10, below range, above range), `haversine_distance` km and mi (uses radius 6367.4447 km, so 111.26 km per degree, documented constant), `generate_series`, `date_spine` day/week/hour and month starting on the 31st, `deduplicate` with non-NULL columns.

## What is realistic for "the tool found real bugs in big projects"

- Honest claim today: fixwitness-style differential checks of dbt-utils macros on DuckDB reproduce a known data-loss bug (#4), plus 2 possibly new ones (#1, #5) and 2 incomplete-fix classes (#2, #3). None is a blockbuster; nothing was found in dbt-core or dbt adapters.
- Not claimable: Snowflake, BigQuery, Postgres results.
- Next hunts with better odds: run `fixwitness sql-equiv` across dialect pairs on sqlglot's own transpile output (needs Postgres locally for the best oracle), and version-diff on dbt-utils tags with randomly generated tables rather than fixed examples. Both need the tool to drive dbt macros directly, which it does not yet do.

## Files

- `sqlglot_duck_to_sqlite.py`, `sqlglot_duck_to_sqlite_output.txt`
- `dbt_utils/`: `dbt_project.yml`, `profiles.yml`, `run_tag.sh`, `models/urls.sql`, `models/misc.sql`, `models/macros_m1.sql.txt` (first probe), `repro_*.sql`, `output_main_667bd8d.txt`
