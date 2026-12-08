# Formal and generated-input equivalence checkers vs fixwitness (7 Dec 2026)

Run today, one run each, no tuning. **Same author wrote the cases, labels and these harnesses as the tool** (caveat).
Cases: 97 = 65 SQL cases (`market23`, `documented_extra`, `fresh_set`) + 32 `upstream_fixes` pairs (58 labelled different, 39 equivalent).
`benchmark/realrepo/holdout.csv` was not read. Environment: Python 3.13, duckdb 1.5.6, sqlglot 30.38.0.
Raw per-case results: `results_*.csv`; harnesses `run_*.py`, `summ.py` (paths point at /tmp clones; they are a record, not packaged).

## Rivals and setup (read from their docs)
| Tool | Kind | Setup used |
|---|---|---|
| provensql 0.2.0 (PyPI, nac7/provensql) | sound: canonical form, Z3 proof, counterexample search; verdicts EQUIVALENT / DIFFERENT / SCHEMA_CHANGE / UNKNOWN | `compare(old, new)`, parses BigQuery dialect; run with and without a catalog (identical results) |
| sql-equivalence-guard 0.1.0 (julianodutraa) | random differential testing with an edge-case bias knob | `run_trials`, 200 trials x 60 rows, schema-driven specs, bias 0.0 (default) and 0.3 (its README's recommended range 0.15-0.35) |
| SQLSolver v1.1.0 (SJTU-IPADS) | formal prover (SMT, Calcite parser) | built from source (needed lombok 1.18.34 instead of 1.18.26 to compile on Java 21); no keys declared |
| VeriEQL (VeriEQL/VeriEQL) | bounded model checker | bound 3 rows/table, PostgreSQL dialect, its patched z3 bindings with z3 4.12.2; `number` mapped to INT (it has no float), no constraints |

Dialect-blind: none of the rivals take per-query dialects, so M13/M14 (same text, different dialect meaning) are invisible to them by design.

## Results (caught bugs / false alarms)
| Tool | 65 SQL | upstream_fixes (32) | all 97 | gave no answer (unsupported/unknown/error) |
|---|---|---|---|---|
| fixwitness (200 inputs) | 33/35, 1/30 | 21/23, 1/9 | 54/58, 2/39 | 2 |
| sql-equivalence-guard bias 0.3 | 21/35, 1/30 | 17/23, 1/9 | 38/58, 2/39 | 2 errors |
| sql-equivalence-guard bias 0 | 12/35, 0/30 | 13/23, 1/9 | 25/58, 1/39 | 2 errors |
| VeriEQL bound 3 | 16/35, 1/30 | 8/23, 0/9 | 24/58, 1/39 | 42 unsupported (OVER 13, EXISTS 8, unknown functions) |
| provensql | 0/35, 0/30 | 5/23, 0/9 | 5/58, 0/39 | 88 UNKNOWN |
| SQLSolver | 0/35, 0/30 | 0/23, 0/9 | 0/58, 0/39 | 84 unknown/not proven/timeout |

Runtime (median per case, this machine): provensql 0.07 s, VeriEQL 0.45 s, SQLSolver 2.0 s (JVM start dominates), guard 3.8 s (bias 0) to 5.5 s (bias 0.3). fixwitness per-case time was not measured separately in this run.

## Honest reading
1. **No case in this suite where a rival caught a bug that fixwitness missed.** fixwitness misses: E01 (DuckDB cannot run it), F04 (needs a string containing `g=`), U20 (literal gap), U26 (our label error). Its two "false alarms" are R01 (the upstream refactor really changes behaviour) and F05c (our label error) - so the real false-alarm rate is lower, but we label them as the files do.
2. **Where rivals beat us:**
   - *Proof.* provensql proved EQUIVALENT on 4 of 39 controls and SQLSolver on 9, with no false proofs on genuine bugs we can attribute to the tool (see 3). fixwitness never proves; it says "no difference on N inputs".
   - *Speed and zero false alarms on the SQL they support* (provensql, SQLSolver 0/39).
   - *Cosmetic edits:* provensql answers in 70 ms; fixwitness ran the full sampling even for comment/whitespace-only edits (fixed in this PR).
3. **Rival soundness notes:** SQLSolver returned EQ on M23 (`NOT IN` vs `NOT EXISTS` with NULLs), a real behaviour difference: it appears not to model NULL semantics here. Its other EQs on bug cases are M13/M14 (dialect-only) and U26 (our label error). VeriEQL (bounded, size 3) answered "equivalent" on 8 bug cases (7 in upstream_fixes), as expected for a small bound.
4. **Coverage is the real gap in the formal tools:** provensql and SQLSolver abstain on 87% (SQLSolver) and 91% (provensql) of these cases (windows, CTE-heavy dbt macros, DuckDB functions); VeriEQL cannot parse 42 of 97. They are complementary: a proof where they can give one, sampling everywhere else.
5. sql-equivalence-guard is the closest design (random inputs, DuckDB). At bias 0 it catches 25/58, at 0.3 38/58, but it needs per-column knobs and our harness gave it no boundary values; fixwitness derives its inputs from the schema and the queries (54/58).

## Top 3 improvements from this comparison
1. **Static shortcut** (implemented here): when both queries parse to the same statement in the same dialect, report equivalent in milliseconds with a stronger statement ("cannot differ on any input"). Guarded: must run on the schema, never across dialects, no simplification.
2. **Prove what can be proven**: add an optional provensql/SQLSolver-style proof stage (canonical form, SMT on predicate rewrites) in front of sampling, so supported rewrites get a real proof and the rest keep the sampled evidence. Medium effort (days), highest value for the "proof" claim.
3. **Cheap schema/output-column check first** (provensql's SCHEMA_CHANGE, U40/U52): report column list changes before sampling, with the exact names. Small effort.
