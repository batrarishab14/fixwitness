# Fresh Step 2 set, first and only run (11 Dec, py3.13, duckdb 1.5.6, sqlglot 30.8.0, pandas 3.1.2), UNTUNED
Set frozen (FROZEN.sha256, committed in 39a3f6d) before this run. 24 cases written by Claude (same author as the tool): 14 mutations (new edits, on the outside functions), 10 controls (equivalent refactors). Labels from tools/probe.py (plain pandas random probe, 600 trials, no fixwitness code): all 14 mutations divergent, all 10 controls equivalent; none dropped.
Run: `PYTHONPATH=src python benchmark/pandas_polars_fresh/run_fresh.py OUT.csv` (engine API with FILE.py:FUNC).
- Mutations: caught 7/14 (F04, F05, F06, F09, F11, F12, F13); wrong PASS 5 (F03, F07, F08, F10, F14); UNSURE 2 (F01, F02: generated tz-aware timestamps vs the function's naive Timestamp comparison).
- Controls: PASS 9, UNSURE 1 (G01, same tz crash), FAIL 0.
- Likely causes of the wrong PASSes (not tuned): schema inferred from module constants includes output names (F03: EFF_FG present, function returns early), `column: str` filled with the first column which is the key (F07, F08), categories = first two columns (F10), empty start frame never generated (F14).
