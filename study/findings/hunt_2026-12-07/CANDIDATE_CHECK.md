# Duplicate check of the 5 remaining candidates, 7 Dec 2026

Read-only. Nothing was filed, commented or sent. Filing stays on hold.

## How it was checked

- Re-ran `repro_all.py` on the latest PyPI releases (pyarrow 26.0.1, polars 2.2.0, pandas 3.1.2, duckdb 2.0.1, numpy 2.5.5). All candidate behaviours reproduce. Note pandas is now 3.1.2 (hunt log said 3.0.5), so H07 holds on the newer pandas too.
- Nightly/main builds were NOT tested: no nightly index or prerelease wheel for pyarrow, polars or pandas was installable from this environment. "Fixed on main" is therefore unknown for all five.
- Upstream search: unauthenticated GitHub issue search by keywords (titles and snippets), then page text of the closest hits. The page text came from a cached copy dated 27 Sep 2026, so issue states and later comments may be stale. A miss is not proof of novelty.
- dbt-utils candidates were verified earlier on main 667bd8d and tags 1.1.1, 1.3.3, 1.4.2 (see `../hunt/HUNT_FINDINGS_2026-12-07.md`).

## Verdicts

| # | Candidate | Reproduces on latest release | Closest upstream | Verdict |
|---|---|---|---|---|
| 1 | pyarrow `replace_substring` with empty pattern allocates until `ArrowMemoryError` | Yes (pyarrow 26.0.1) | No title match in apache/arrow. Same class as #55842 (`split_pattern_regex`, empty match) and #28514 (replace_substring_regex invalid arrays, closed) | **Reportable** |
| 2 | pyarrow -0.0 vs 0.0 distinct in `unique`, `group_by`, `is_in` | Yes | #46183 (open): `is_in([0.0])` misses `-0.0`; per cached page, a maintainer suggested special-casing the hash of -0.0 and noted the swiss-table (group_by) path has the same problem. #26214 is the old JIRA on dictionaries | **Duplicate in root cause.** Our extra value: repro covers `unique`, `group_by`, `value_counts`, vs polars/pandas/duckdb. Best action is a comment on #46183, not a new issue |
| 3 | pandas / Polars `rolling` sum and mean: NaN after a window sum overflows to inf | Yes, both | Polars #12682 (`-inf` then NaN in rolling_mean), #18919, #19001 (maintainer: window is recomputed when inf/NaN leaves it). pandas #45647 (overflow skipped by disjoint windows gives NaN) | **Known class.** Our case is overflow from finite values with consecutive windows, which these do not exactly cover. Low value; at most a comment with the repro |
| 4 | dbt-utils `generate_surrogate_key` separator collision (`['a-','-b']` = `['a','--b']`) | Yes, DuckDB and Postgres, main and 3 tags | No title match. Related: #1015 (open, custom delimiter), #1128 (closed, salt) | **Reportable, low-medium.** Maintainers may call it a known limit of a delimiter hash. Frame it as a request to document or fix |
| 5 | dbt-utils `date_spine` with start = end errors `upper bound must be positive` | Yes, 4 versions | #751 "date_spine doesn't work when start_date and end_date are the same". Cached page: maintainer proposed closing as wontfix (end date is exclusive, workaround is end = start + 1) | **Duplicate / by design.** Do not report |

Summary: 2 reportable (1, 4), 1 duplicate to comment on (2), 1 known class (3), 1 by design (5).

## Paste-ready report: #1 pyarrow `replace_substring` empty pattern

Title: `[C++][Python] pc.replace_substring with an empty pattern allocates until it fails`

```python
import pyarrow as pa, pyarrow.compute as pc
pc.replace_substring(pa.array(["abc"]), "", "-")
# pyarrow.lib.ArrowMemoryError: realloc of size 1073741824 failed
```

Expected: `['-a-b-c-']`, the same as Python `'abc'.replace('', '-')`, Polars `str.replace_all('', '-', literal=True)`, and pyarrow's own `pc.replace_substring_regex(pa.array(['abc']), '', '-')`.

Actual: the kernel keeps growing its output buffer until allocation fails (it failed at a 1 GiB realloc under a 2 GiB address-space limit; with no limit it would keep growing). This is a denial-of-service shape for any service that passes user text as the pattern. Related: #55842 (same class in `split_pattern_regex`).

Versions: pyarrow 26.0.1, Python 3.x, Linux. Not tested on main. Suggested fix: treat an empty pattern as an error (`ArrowInvalid`) or match Python semantics, and add a test. Run the repro under `resource.setrlimit(RLIMIT_AS, ...)` to avoid exhausting memory.

## Paste-ready report: #4 dbt-utils `generate_surrogate_key`

Title: `generate_surrogate_key can return the same key for different inputs when a value contains the separator`

> `generate_surrogate_key(["'a-'", "'-b'"])` and `generate_surrogate_key(["'a'", "'--b'"])` return the same hash, `78846460b65a12f8693a492a567c562e`, because fields are joined with `'-'` and values can contain `'-'` (both concatenate to `a---b`). Reproduced with dbt-core 1.12.8 + dbt-duckdb 1.11.1 and with dbt-postgres on Postgres 16, on dbt-utils main (667bd8d) and tags 1.1.1, 1.3.3, 1.4.2.
>
> This is probably a known limit of a delimiter-joined hash. Would a fix be welcome (for example prefixing each value with its length, or escaping the separator), or should the docs state that the key is only unique when no value contains `-`? Changing output would alter existing keys, so a flag like the existing legacy-behaviour variable may be needed. Related: #1015 (custom delimiter).

Repro file: `../hunt/dbt_utils/repro_surrogate_key.sql`.

## Comment draft for #46183 (only if the owner wants to add to an existing issue)

> Same root cause outside `is_in`: in pyarrow 26.0.1, `pc.unique(pa.array([0.0, -0.0]))` returns both values, `pa.table({"x": [0.0, -0.0], "v": [1, 2]}).group_by("x").aggregate([("v", "sum")])` returns two groups, and `pc.is_in(pa.array([0.0, -0.0]), value_set=pa.array([0.0]))` gives `[True, False]` while `pc.equal(0.0, -0.0)` is True. Polars, pandas and DuckDB all merge the two zeros.

## Not done

Nightly/main re-run; full reading of issue comment threads (cached copies only); Snowflake/BigQuery.
