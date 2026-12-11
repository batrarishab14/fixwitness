# Step 2 first runs (11 Dec, py3.13, duckdb 1.5.6, sqlglot 30.8.0, pandas 3.1.2, polars 2.2.0)
No tool code changed between runs; only the runner invocation differs. Cases are Claude-written or claim-labelled (same-author caveat).
- run1: `fixwitness verify before.py after.py --json` (no function name). Most cases stop at "0 public functions / write FILE.py:FUNCTION": a runner omission, not a tool measurement.
- run2: engine API with `FILE.py:FUNCTION` on both sides (the CLI `verify` rejects `FILE:FUNC` paths because it checks `is_file`; usability gap).
- run2 is the number to quote. No tuning on the frozen cases; any later fix is tuned and listed separately.
- M14 (outside row, claimed equivalent) = FAIL_DIVERGENCE: "output column names changed ['SEASON_GAMES'] -> ['value']", i.e. a pandas Series name vs a numpy array. Treated as a false alarm of the normaliser pending adjudication.

## run3 = TUNED (after the 11 Dec fixes, same frozen cases; not an untuned number)
Fixes: extra-argument filling (callargs.py: second frame, int/str/list/date params), module-constant and parameter-driven schema inference, and for pandas<->polars pairs: Series name ignored, pandas index not data, NaN == null.
- Outside 16: PASS 9, FAIL 2, NEEDS_SCHEMA 1, UNSURE 4. M01 FAIL = real null difference (float(None) raises in the Polars version, pandas gives NaN). M09 FAIL = tool artifact (the function requires `indexed` to be indexed by the key; generated frames have a default index).
- Mutation 11 (ours): caught 2 (IR2, NN1); wrong PASS 5 (IR3 index reset, JK1/JK3 join type, NN2, NN4); UNSURE 3; NEEDS_SCHEMA 1. Recall 2/11, far under the 80% bar.
- Controls 10: PASS 7, FAIL 0, UNSURE 2, NEEDS_SCHEMA 1.
- Why the misses: generated frames always have a default index; the key columns are not unique, so the old code crashes on 66/70 inputs for compute_delta (4 left); `calibration: dict` style parameters cannot be invented.
