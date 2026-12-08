# Proof stage before sampling (8 Dec 2026)

`src/fixwitness/sqlprove.py` tries to *prove* two queries equivalent before any input is generated. It answers only
"proved equivalent (stage, rules used)" or nothing; on nothing, sampling runs exactly as before ("no difference on N
generated inputs", still not a proof). Rules and why each is valid: the module docstring. Unit tests, including
near-miss pairs and `NOT IN` vs `NOT EXISTS` (M23): `tests/test_sqlprove.py` (plain unittest, skipped without sqlglot/duckdb).

Run: `PYTHONPATH=src python benchmark/proof_stage/run.py` (one run, 200 inputs, seed 1337, Python 3.13, duckdb 1.5.6,
sqlglot 30.38.0). Raw per-case rows: `results.csv`. **Same author wrote the cases, the labels and the prover.**

## Results
| Set | Cases | Proofs on equivalent controls | Proofs on cases labelled different | Sampling time avoided |
|---|---|---|---|---|
| 97 (65 SQL + 32 upstream_fixes), **tuned** (the rule list was extended after reading its 39 controls: `double-not`, `union-order`) | 58 different, 39 equivalent | 4 / 39 (M03c, M04c, E03c, E13c) | 1 (U26, see below) | 42.6 s (5 proofs) |
| fresh_set2, **untuned** (first run, before the two added rules, and again after: unchanged) | 9 different, 9 equivalent | 0 / 9 | 0 | 0 s |

- **Wrong proofs: none.** The one proof on a case labelled `different` is U26, where the label is our own error, already documented in `benchmark/upstream_fixes/README.md` (the two DuckDB renderings differ only by parentheses). 0 of the other 57 bug cases and 0 of the 9 fresh_set2 bugs are proved. M23 (`NOT IN` vs `NOT EXISTS`, NULLs) is never proved.
- **Cost:** the prover takes a median 3 ms per case (max 93 ms, 0.65 s over all 115). Sampling the five proved cases took 5.7 to 13.7 s each on this machine (42.6 s total), so each proof saves that.
- **Coverage is small.** 4 of 39 controls (provensql proved 4, SQLSolver 9 in `../rivals/formal/`; those tools handle joins and subqueries this prover does not). 0 of 9 on fresh_set2. Most real rewrites (CTE inlining, NULLIF/CASE forms, window rewrites, anti-join forms) are not modelled and are sampled.
- Dialects: both queries must be in the same dialect, so the cross-dialect controls (M13c, M14c, M17c, M18c) are never proved. A proof also needs both queries to run on ordinary rows of the schema.

## Trust assumptions
Parsing is sqlglot's (it treats `ifnull`/`nvl`/`coalesce` as one function and drops an explicit `NULLS FIRST/LAST` that equals the dialect default). Equality is compared on the syntax tree, not on printed text. Rewrites are skipped inside un-aliased select items (their text names the output column), and AND/OR reordering is skipped around division, casts and function calls.
