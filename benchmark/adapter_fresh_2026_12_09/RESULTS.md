# Fresh pandas and Polars accuracy, one untuned run (2026-12-09)

Cases written 2026-12-09 before any run (label hashes in LABELS.sha256). Author: Claude (Haiku), same-author caveat.
Blind second-reviewer check: NOT DONE yet. Labels are the frozen ones.
Run: `python run_fresh.py results_untuned_run1.csv` with fixwitness at this commit, pandas 3.1.2, polars 2.2.0.

| adapter | wrong edits caught | correct edits flagged (false alarms) |
|---|---|---|
| pandas | 25/25 | 1/25 (PC05, astype int64 on int id; not yet diagnosed) |
| Polars | 25/25 | 2/25 as labelled (LC23, LC24), but both are label errors, see below |

## Label review after the run (frozen labels unchanged in the table above)
- LC23: `is_between(-1e18,1e18)` drops 1e19, `is_finite()|is_null()` keeps it. Real difference, label should be `different`.
- LC24: `when(x>0).then(1).otherwise(0)` gives 0 on null, `(x>0).cast(Int64)` gives null. Real difference, label should be `different`.
- With those two relabelled, Polars false alarms = 0/23 correct.

Corrected: pandas caught 25/25, false alarms 1/25. Polars caught 27/27, false alarms 0/23.
Tuned: no. Nothing was tuned; no generator or adapter code changed.
