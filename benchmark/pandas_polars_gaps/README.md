# Python "gaps" set (frozen 12 Dec): 12 mutations + 9 equivalent refactors, pandas and Polars

Written by Claude (same author as the tool) after the Gemini generator ideas were read, **before** any fixwitness run on it.
Not used for tuning. Labels: `tools/probe.py` (plain pandas/Polars on random frames with nulls and boundary dates; no fixwitness code).
Mutations with no difference in 600 trials are dropped (none were, after one probe bug fix: pandas dates were not converted to datetime64; no fixwitness run existed yet).
`FROZEN.sha256` (v1, committed in c448010 before the first run). `FROZEN_v2.sha256`: v2 adds a `SCHEMA = {...}` line to the 10 two-frame/groupby cases.

| Run | Code | Mutations caught | Controls flagged |
|---|---|---|---|
| run1 (untuned, v1, no SCHEMA on two-frame cases) | main (d218b2f) | 3/12 | 1/9 (K07) + 2 UNSURE |
| run1 (untuned, v1) | this PR | 9/12 | 1/9 (K07) + 2 UNSURE |
| run2 (v2, SCHEMA added after seeing run1: tuned) | main | 5/12 | 0/9 |
| run2 (v2) | this PR | 11/12 (N10 mean->median missed) | 0/9 |

The run1 K06/K07/K08 and N07-N09 problems were case-authoring defects (columns could not be guessed from `m['pts_c']`), the same on main and on this PR.
Quote **9/12 untuned (same-author)**; the 11/12 is after a case-authoring fix.
Reproduce: `PYTHONPATH=src python benchmark/pandas_polars_gaps/run_gaps.py OUT.csv`.
