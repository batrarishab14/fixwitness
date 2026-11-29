# Study run 9 (29 Nov 2026): fill a column the change uses that is empty in every row, compared with run 8

Run 9 = GitHub run 46233812223 on 6f809ca (PR #11, merged), results on branch `study-results-run23`; run 8 = `study-results-run22`. 116 candidates.
Computed from the two results.csv files, benchmark/realrepo/runs/run5/bug_inspections.csv and benchmark/realrepo/holdout.csv.

## Verified
- All 23 hand-confirmed catches are still FAIL. Refactor FAILs: the same 2 (fivetran_log@v2.4.0-a1, netsuite@v1.7.0): no new false alarm.
- Regression check: 13 of 13 as expected.
- Bug outcomes: FAIL 34 -> 35, PASS 27 -> 27, not checked 12 -> 11. Refactors: PASS 20 -> 24, not checked 21 -> 17, FAIL 2 -> 2
  (four refactors that could not be exercised now run and give no difference).
- Outcome changes vs run 8 (6): fivetran_log@v0.5.4 (held-out) PASS -> FAIL; quickbooks@v0.9.1 (tune) not checked -> PASS; and four refactors not checked -> PASS.

## Hand-read of the new FAIL
fivetran_log@v0.5.4 (held-out half). Release note: "The `fivetran_log__connector_status` model has been adjusted to filter out all logs that contain a
`transformation_id`" (transformation logs are not always JSON and broke parsing). The real diff adds `where transformation_id is null` in a new
`transformation_removal` CTE (read in the repository). Finding: `last_sync_completed_at` for a connector changes from empty to a timestamp. With the
unfixed query, rows that carry a transformation id are counted; with the fix they are not. Reading: **matches (confirmed catch)**.
Inference, not shown in the results file: the seed's `transformation_id` column is empty, and the fill gave it values, which is what lets the filter matter.

## Not achieved
quickbooks@v0.9.1, the case this change was written for, did not become a catch: it now runs (was "not checked") and gives PASS. The fill reached it, but no
input produced a difference. Not diagnosed further; do not claim it.

## Confirmed catches now
**24 of 63 checked** (38%; 23 before; 22 at the protocol run). Held-out half: **11 of 32** (10 before); tune half: 13 of 31 (unchanged). The new catch is in the
held-out half. The generator was designed from the quickbooks pattern (tune half).
