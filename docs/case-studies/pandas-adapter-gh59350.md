# Study: can the pandas adapter catch GH#59350 without being told about it?

Every number below was produced by `PYTHONPATH=src python benchmark/pandas_adapter/study_59350.py` on 5 Dec 2026, pandas 3.0.5 (installed in the sandbox; this version still has the bug). Function under test: the reporter's `groupby("group").resample("1min", on="datetime").agg({"value": "sum"})`, schema only: `datetime: timestamp, group: str, value: int`.

Method: invariance check. Run the same function on the same rows twice, once with the default index and once with other index labels (`PandasAdapter(perturb_after=MODE)`). A function that does not read index labels must give the same result.

## Result 1: core generator before f564f099 - MISS on the silent wrong result

With the earlier core generator (e5398f4e) the "reversed" and "duplicate" index modes passed, so the silent wrong result was missed. The time column held one instant and no input had rows at different times to mix up. Crashes on NaT in the resample key made the "shuffled" and "offset" fails noise (inferred from the traceback of the default side).

## Result 2: core generator at f564f099 (distinct ascending timestamps + repeated key table), no adapter-side inputs - CATCH

Run: `PYTHONPATH=src python benchmark/pandas_adapter/study_59350.py`, pandas 3.0.5, both column orders (datetime first, key first).

| Index mode | verdict | smallest input | what differs |
|---|---|---|---|
| reversed | fail | 2 rows | the two timestamps (06:00 and 07:00) are swapped between the two rows |
| shuffled | fail | 2 rows | same swap |
| offset (labels 10, 11...) | fail | 1 row | default side fine; other side `IndexError` (labels used as positions) |
| duplicate | fail | 2 rows | rows get the wrong timestamp (both 06:00) |

All 4 modes at n=3 and n=10, and in both column orders: 12 of 12 runs failed as expected. The adapter's own `_ordered_inputs` workaround was removed; this result is from the core generator alone.

## Controls (tests/test_equiv_pandas.py)

* A label-independent groupby-sum is never flagged in any of 4 non-default index modes (0 false positives of 4).
* An equivalent refactor (`groupby().sum()` vs `agg(as_index=False)`) passes; `sum` vs `max` fails with a 1-2 row input.
* A deliberately label-dependent function is caught.

## Limits (honest)

* Verified only on pandas 3.0.5 with the bug present. I did not run a patched pandas here, so "a fixed pandas passes" is expected, not measured, in this study (the earlier case study patched a copy of 3.1.2 by hand).
* The generator additions (ordered timestamps, repeated key) were written after the first miss was reported, so this is a fixed miss, not a blind catch. They are general rules, not a #59350 special case, but the study is one bug and shows no catch rate.
* Crashes count as results; NaT crashes in the pandas resample path create noise when comparing different index modes (visible in Result 1). A follow-up should compare crash classes rather than treating a crash vs a result as a bug unless the crash is caused by the perturbation.
