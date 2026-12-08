# Migration mode benchmark: 34 documented pitfalls on real engines (8 Dec 2026)

Run: `PYTHONPATH=src python benchmark/migration_engines/run.py 2` (about 2.5 minutes). Engines actually executed: DuckDB 2.0.1,
SQLite 3.53.1, PostgreSQL 16.15 (a throwaway local server, `C` collation). Python 3.13, sqlglot 30.38.0. Raw rows: `results.csv`
(final), `results_run1_untuned.csv` (first run, before any fix), `results_run2_fixed_labels.csv`.

**Who wrote the cases:** the tool's author (same-author caveat). 34 pitfalls, each with an old query, a naive port (usually the same
text) and, where a simple equivalent exists, a correct port as a false-alarm control; plus 6 plain queries that need no change. Sources
are in `cases.py` (vendor pages fetched on 7 Dec 2026; `doc_confirmed=False` means the exact sentence was not found on the page and the
behaviour is known only from running it).

## Numbers (200 generated inputs per check, seed 1337)

| Run | Naive ports caught | Controls flagged (false alarms) | Status |
|---|---|---|---|
| 1: first run, nothing changed after | 22 of 34 | 11 of 40 | **untuned** |
| 2: after fixes below | 30 of 30 | 2 of 34 | tuned (fixes made after seeing run 1) |
| 3 (final): after fixing one comparison bug | 30 of 30 | 0 of 33 | tuned |

**Quote the untuned run: 22 of 34 caught, 11 of 40 flagged.** What run 1 showed and what was changed:
- 8 of the 12 misses were the tool's design: when the *new* query fails on the target engine (missing function, strict cast, overflow,
  unsupported syntax) it reported `error` instead of a finding. In migration mode that failure is the finding; changed.
- 4 of the 12 misses (M23, M31, M32, M34) were my wrong expectations: the two engines agree on all 223 inputs. They are moved out of
  the pitfall count and kept as no-difference controls (so 30 pitfalls remain, not 34).
- Most of the 11 "false alarms" were my "correct" ports being wrong (the tool was right): NULL `id` sorting, `round_even` arity, a regex
  cast that is not SQLite's prefix parse, month-end overflow, and ports identical to the naive one. I removed the control where no simple
  equivalent exists (M15, M16, M17, M22, M24, M30, M33) and fixed the ones that had a simple fix. One was a real bug in the shared
  comparison (`5` on one engine and `5.0` on another sorted to different positions when order is ignored); fixed in `equiv/types.py`.
- Because those fixes were made after looking at the results, runs 2 and 3 are not an out-of-sample measurement.

## Pairs actually executed
| Pair (old -> new) | Pitfalls |
|---|---|
| sqlite -> postgres | 10 |
| sqlite -> duckdb | 7 |
| postgres -> duckdb | 5 |
| postgres -> sqlite | 5 |
| duckdb -> postgres | 3 |

Not covered as a pitfall pair: duckdb -> sqlite (only one plain control). **Snowflake, BigQuery, Spark, MySQL, T-SQL and Oracle are not
executed anywhere here**: with `--old-engine snowflake` the query is translated by sqlglot and run on DuckDB, the record says
`SIMULATED`, and no number here says how well that matches the vendor engine. See `docs/DIALECT_COMPAT.md` for the older, weaker probe table.

## Categories the 30 caught pitfalls fall in
integer vs decimal division 4, NULL ordering 4, NULL handling 4, rounding 3, row set 3, function not available 3, text 2, and one each
division by zero, syntax not accepted, cast error, overflow, other error, date/time, type.

## Limits
Cases and controls by one author; the generator's inputs favour the columns' edge values; Postgres ran with the `C` collation, so text
ordering differences (en_US vs C) are not measured; one table schema (id, a, b, x, s, d); JOIN, window and aggregate-order pitfalls are not
in the set. Equivalent means "no difference on 200 generated inputs", not a proof.
