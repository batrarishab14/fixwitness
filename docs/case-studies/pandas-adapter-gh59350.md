# Study: can the pandas adapter catch GH#59350 without being told about it?

Every number below was produced by `PYTHONPATH=src python benchmark/pandas_adapter/study_59350.py` on 5 Dec 2026, pandas 3.0.5 (installed in the sandbox; this version still has the bug). Function under test: the reporter's `groupby("group").resample("1min", on="datetime").agg({"value": "sum"})`, schema only: `datetime: timestamp, group: str, value: int`.

Method: invariance check. Run the same function on the same rows twice, once with the default index and once with other index labels (`PandasAdapter(perturb_after=MODE)`). A function that does not read index labels must give the same result.

## Result 1: core generator alone (equiv.generate.generate_inputs) - MISS on the silent wrong result

| Index mode | verdict | what it found |
|---|---|---|
| reversed | pass (miss) | n=3 and n=10 |
| duplicate | pass (miss) | |
| shuffled | fail | a crash on the default side (NaT in the resample key, seen in the traceback) vs a result: noise, not the bug (inferred) |
| offset | fail | 2-row input; default side crashed on NaT, other side IndexError: noise |

Why: the core pools give the time column one repeated instant and include NaT, so no input has two rows at different times in one group. The reporter's bug needs exactly that. **The core generator misses #59350's silent wrong result.** (Verified by the run above, not inferred.)

## Result 2: plus the adapter's `_ordered_inputs` (distinct increasing timestamps, repeated keys, no nulls) - CATCH

| Index mode | verdict | smallest input | difference |
|---|---|---|---|
| reversed | fail | 2 rows | default: 100 at 00:00, 200 at 00:01; reversed index: 200 at 00:00, 100 at 00:01 (the reporter's exact repro) |
| shuffled | fail | 2 rows | same swap |
| offset (labels 10, 11) | fail | 1 row | default fine; other side `IndexError` (labels used as positions) |
| duplicate | fail | 2 rows | default two rows; other side one row, 300 (rows merged) |

All 4 modes found it at n=3 and n=10 generated inputs, each shrunk to 1-2 rows.

## Controls (tests/test_equiv_pandas.py)

* A label-independent groupby-sum is never flagged in any of 4 non-default index modes (0 false positives of 4).
* An equivalent refactor (`groupby().sum()` vs `agg(as_index=False)`) passes; `sum` vs `max` fails with a 1-2 row input.
* A deliberately label-dependent function is caught.

## Limits (honest)

* Verified only on pandas 3.0.5 with the bug present. I did not run a patched pandas here, so "a fixed pandas passes" is expected, not measured, in this study (the earlier case study patched a copy of 3.1.2 by hand).
* The catch depends on `_ordered_inputs`, which was written after seeing the miss in Result 1. It is a general rule (distinct ordered values, repeated keys), not a #59350 special case, but the study is one bug, so it does not show a catch rate.
* Crashes count as results; NaT crashes in the pandas resample path create noise when comparing different index modes (visible in Result 1). A follow-up should compare crash classes rather than treating a crash vs a result as a bug unless the crash is caused by the perturbation.
