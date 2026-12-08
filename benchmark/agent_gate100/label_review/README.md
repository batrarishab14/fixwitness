# Independent second review of the oracle's "wrong edit" labels (8 Dec 2026)

A fresh Claude Sonnet 5.5 reviewer got only old code, new code, schema and request for the 35 oracle-different tasks (32 scored + S2_19, S3_20, S1_11 excluded). It did not see the oracle output, `check_edit` verdicts or any results file, and could run duckdb/pandas. Raw output: `blind_review_sonnet.csv`. Same-author caveat: same model family as the task writers and fixwitness's author, so this is a second reader, not an outside one.

Reviewer counts: DIFFERENT 25, DEBATABLE 8, SAME 2.

## Disagreements with our labels
- **P_09: reviewer said SAME, our label DIFFERENT.** I re-ran old and new on the oracle's input: the outputs differ (`groupby.sum().unstack().fillna(0)` vs `pivot_table(..., fill_value=0)` give different column sets when a column's sales are all NaN). Reviewer judged by reading, not running; our label stands.
- **S1_11: reviewer SAME.** Already excluded (old reads `current_timestamp`, output is time-dependent). Agrees with the exclusion.
- **P_20 and S1_12:** we tagged DEBATABLE, reviewer says DIFFERENT (P_20: new returns a different column set and drops NaN-only groups; S1_12: new returns a row on empty tables). Treating them as clear wrong edits would make the not-debatable count larger.
- **P_04:** reviewer says DEBATABLE (old nulls non-null x for NaN-group rows, an old quirk); we counted it as clear wrong.
- Agreed DEBATABLE: P_06, P_28, P_30, P_31, S1_14. Agreed excluded: S2_19, S3_20.

Net effect: no label changes the 32-wrong denominator (P_09 stands); the "not debatable" subset moves between 22 and 25 depending on whose tags are used. Headline gate numbers are unchanged.
