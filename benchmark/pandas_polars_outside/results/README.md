# Step 2 first runs (11 Dec, py3.13, duckdb 1.5.6, sqlglot 30.8.0, pandas 3.1.2, polars 2.2.0)
No tool code changed between runs; only the runner invocation differs. Cases are Claude-written or claim-labelled (same-author caveat).
- run1: `fixwitness verify before.py after.py --json` (no function name). Most cases stop at "0 public functions / write FILE.py:FUNCTION": a runner omission, not a tool measurement.
- run2: engine API with `FILE.py:FUNCTION` on both sides (the CLI `verify` rejects `FILE:FUNC` paths because it checks `is_file`; usability gap).
- run2 is the number to quote. No tuning on the frozen cases; any later fix is tuned and listed separately.
- M14 (outside row, claimed equivalent) = FAIL_DIVERGENCE: "output column names changed ['SEASON_GAMES'] -> ['value']", i.e. a pandas Series name vs a numpy array. Treated as a false alarm of the normaliser pending adjudication.
