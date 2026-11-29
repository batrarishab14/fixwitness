# Study run 10 (29 Nov 2026): linked keys named for their role, compared with run 9 (a negative result)

Run 10 = GitHub run 46250713965 on 3e3f892 (main + a generator linking a key column named for its role, e.g. `item_expense_item_id`, to the table its
name ends with, + three report changes), results on branch `study-results-run24`; run 9 = `study-results-run23`. 116 candidates. Computed from the two results.csv files.

## Verified
- **No candidate changed outcome** between run 9 and run 10 (bug: FAIL 35, PASS 27, not checked 11 in both; refactors: PASS 24, FAIL 2, not checked 17 in both).
- All 24 hand-confirmed catches are still FAIL; the same 2 refactor FAILs; no new false alarm. Regression check 13 of 13; migration benchmark unchanged (default 0 of 8 correct flagged, 9 of 9 caught).
- **quickbooks@v1.6.2 and quickbooks@v1.9.2, the two cases the generator was written for, are still PASS.**

## Reading
The generator is safe but had no measured effect on these packages, so it was **not merged** (code with no measured benefit is not worth its complexity). Why it did not help is not
established: the linked key may not be the barrier (the fallback needs a specific combination of empty and set columns), or the seed's link was already in a form the existing linking handles.
The commit is kept in the repository history of the experiment (917c0e3 on the earlier branch state) should it be needed.

## What this teaches (and is reported as a negative result)
A generator that is right in a miniature is not a catch on the real packages. Of the generators tried so far (fan-out of two matching rows, fill an all-empty column, link a role-named key),
the first two each added one confirmed catch in the held-out half and the third added none.
