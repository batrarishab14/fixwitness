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

## PC05 diagnosis (2026-12-09)
PC05 is also a label error, not a false alarm. The generator puts NULLs in the `id` column. Old code `df.astype({"id": "int64"})` raises `ValueError: cannot convert NA to integer`, while new code `df` returns the frame. Old and new behave differently on NULL ids, so the correct label is `different`.
- Corrected pandas false alarms: 0/24 correct edits (PC05 relabelled to a real difference).
- Corrected totals: pandas caught 26/26 wrong, 0 false alarms in 24 correct; Polars caught 27/27 wrong, 0 false alarms in 23 correct.
- Frozen label file cases_pandas_fresh.py is unchanged; the relabels are listed here only, so the original hashed labels stay auditable.
- Blind second-reviewer label check: still NOT DONE. The re-labels above come from one reviewer (the author).

## Blind second-reviewer check (2026-12-09)
A fresh Sonnet reviewer saw only anonymised old/new code and schemas (blind_id, no ids, no expected labels, no verdicts). Key kept outside the repo. Agreement with frozen labels: 97/100.
- LC23 and LC24: reviewer agrees they are `different`. Confirms the relabel above.
- PC24 (`strip()` vs `strip(" ")`): reviewer says `different`, because `strip()` also removes tabs and newlines. Frozen label stays `equivalent` (this is an open dispute). fixwitness did not flag it. If the reviewer is right, this is one missed case, not a false alarm.
- Reviewer's reasons were thin for most entries ("see label"). Its written reasons only cover about 17 of 100.

## Original vs corrected numbers (side by side)
| adapter | frozen-label false alarms (original) | after relabels (PC05, LC23, LC24) | wrong caught |
|---|---|---|---|
| pandas | 1/25 (PC05) | 0/24 | 25/25 original, 26/26 corrected with PC05 moved to wrong |
| Polars | 2/25 (LC23, LC24) | 0/23 | 25/25 original, 27/27 corrected |
Open: PC24 disputed (reviewer says different, we say equivalent). Its status is unresolved and counts as 0 misses in the table until settled.

## PC24 settled by command (post-run relabel)
Old `strip()` vs new `strip(" ")` on `cust = "\tab\n"`: old returns `ab`, new returns `\tab\n`. Real difference, so the label is wrong. Relabelled PC24 to `different` after the run. fixwitness returned `pass` (equivalent), so this is one MISS, not a false alarm. The original frozen label was `equivalent`, and the original false-alarm numbers stay as they were (pandas 1/25 from PC05, Polars 2/25 from LC23 and LC24).
Corrected totals: pandas wrong caught 26/27 (PC24 missed), false alarms 0/23 correct. Polars unchanged: 27/27 caught, 0/23 false alarms.
Open: a real miss on pandas that is not yet fixed. Any fix must be a labelled tuned fix, not part of this untuned run.
