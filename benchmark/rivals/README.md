# Rival tools vs fixwitness on the documented SQL cases

Run: `python benchmark/rivals/run.py` (about 3 minutes), then `python benchmark/rivals/summarize.py` (tables in [RESULTS.md](RESULTS.md)).
Raw per-case verdicts: `results.csv` (rivals), `fixwitness_<set>.csv` (fixwitness, from each set's own `run.py`, 200 inputs, seed 1337).
Cases: the 65 SQL cases of `market23`, `documented_extra`, `fresh_set` (35 bug cases, 30 equivalent controls), labels as committed there.
`benchmark/realrepo/holdout.csv` was not read. Versions: duckdb 1.5.6, sqlglot 30.8.0, reladiff 0.6.0, sqlmesh 0.236.4, datacompy 1.3.0.

## Rivals and how each was set up
| Rival | What it is | Setup |
|---|---|---|
| `sqlglot_diff` | sqlglot's AST edit script (what SQLMesh uses to classify changes) | "different" if any non-Keep edit |
| `sqlglot_canonical` | sqlglot `optimize()` (qualify, simplify, normalise) on both queries, then compare text | schema given |
| `multiset` | dbt `audit_helper.compare_queries` logic (rows only in A or only in B, `EXCEPT ALL` both ways) | **emulated in DuckDB SQL, the dbt package itself was not installed** |
| `datacompy` | `PandasCompare` on the two outputs | join key = all output columns plus occurrence number |
| `reladiff` | the maintained fork of data-diff, real package | same synthetic key (as an integer id: it rejects text keys) |
| `sqlmesh` | `sqlmesh.core.table_diff.TableDiff.row_diff` on a DuckDB adapter, real package | same synthetic key |

The last four need data. Each query pair is run in DuckDB (non-DuckDB dialects are transpiled with sqlglot) on 3 random databases of 1000 rows per table, seeds 1, 2, 3; the tool says "different" if any of the 3 differs. Two sample configurations:
- **generic**: 5% NULLs, small shared value domains so joins match (12 words, ints 0..40, numbers on a 0.25 grid so float summation order does not create false differences, dates over 2023-2025), duplicates occur by chance.
- **edge**: the above plus 15% NULLs, empty and blank strings, case variants, 0 and negatives, large numbers, and dates on Feb 29, Dec 31, Jan 1, Jul 1, Mar 31. **This is generous to the rivals: I chose these after seeing which classes the cases exercise**, and it is the work fixwitness automates.

Both: `default_null_order='nulls_last'` (Postgres/Snowflake style; plain DuckDB 1.5.6 differed on one control, M07c, otherwise). Not given: dbt unit tests (need hand-written fixtures per case), real production data, a warehouse.

## Result (65 cases; bug cases caught / controls flagged)
| Tool | Caught | False alarms | Could not run |
|---|---|---|---|
| sqlglot_diff | 35/35 | 27/30 | 0 |
| sqlglot_canonical | 35/35 | 26/30 | 0 |
| multiset (audit_helper logic), generic sample | 27/35 | 3/30 | 2 |
| multiset, edge sample | 31/35 | 3/30 | 2 |
| datacompy, generic / edge | 26/35, 31/35 | 4/30, 5/30 | 2 |
| reladiff, generic / edge | 21/35, 25/35 | 2/30, 2/30 | 9, 11 |
| sqlmesh table_diff, generic / edge | 20/35, 24/35 | 1/30, 1/30 | 10, 10 |
| **fixwitness** | **33/35** | **2/30** | 2 |

Per set tables and the list of wrong cases per tool are in RESULTS.md.

## Honest reading
1. **Static diff is useless here.** It "catches" all 35 only because it flags nearly every change, including 26-27 of the 30 correct rewrites. It cannot say whether a change matters.
2. **Rivals are close when the sample data is good.** `audit_helper`-style multiset diff on the edge sample caught 31/35 with 3/30 false alarms; fixwitness caught 33/35 with 2/30. The gap is 2 bug cases (E03, F02), on n = 35. That is not a significant difference, and the edge sample was shaped by knowledge of the cases.
3. **With a generic sample the rivals drop to 20-27/35**, mainly the empty-string cases (E04-E07: no empty strings in the sample), NULL ordering/join-key cases and rare-value cases. fixwitness's value is generating those inputs automatically, so the user does not need to know them in advance.
4. **E01 cannot be run by anyone** (DuckDB cannot execute the query), so the real ceiling is 34. F04 is missed by every tool except the static ones (needs a string containing `g=`). F05c is a labelling error in the fixwitness fresh set (see its README) and flags in every sample tool as well. M18c is flagged by fixwitness with DuckDB 1.5.6 (float division by zero returns `inf` where Spark gives NULL); `market23/README.md` says 0/12 and was written with an older DuckDB, so that README number does not currently reproduce.
5. **Tool limits seen in this run:** reladiff and sqlmesh fail on an empty output table (reladiff raises `EmptyTable`; sqlmesh hit a type conversion error on the synthetic key and an `inf` cast). Both need a unique key, so for outputs without one a synthetic key had to be built. These are friction from my wrapping as much as tool defects.

## What rivals cannot do (by design, not a bug)
- They compare **data you already have**. They do not generate NULL, duplicate, empty-table, tie, boundary-date or empty-string inputs, so a bug that your sample does not exercise passes.
- They need both versions **materialised** (a warehouse or database and a key, or a full-outer-join script). fixwitness needs only the two code versions and a schema, and runs offline.
- None emits a **replayable proof or counterexample** (minimal input rows plus both outputs, with a hash of inputs and versions) that a reviewer can re-run.
- Static diff has no notion of equivalence; sample diff has no notion of "the sample was too small to tell".
- fixwitness cannot do what they do on production data: it will not see a bug that exists only in your real data (M09-M11 type cases), and it is not a data-quality monitor.

## Caveats
Same author wrote the cases, the labels, the rival harness and the tool; the cases are SQL renderings we wrote. n is small. The rivals were not tuned after seeing results, apart from fixing harness defects found in a first run (float-sum noise and NULL order default), which were fixed for all tools equally. Rival setups are my best fair reconstruction, not the vendors' recommended workflow, and `audit_helper` is emulated.
