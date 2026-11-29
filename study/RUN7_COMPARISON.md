# Study run 7 (28 Nov 2026): exercise-synthesis merged, compared with run 6

Run 7 = GitHub run 46204382351 on 4b0ac69 (main + README + exercise-synthesis, merged as PR #8 = f04f94c), results on branch
`study-results-run21`. Run 6 = `study-results-run19`. 116 candidates in both. Computed from the two results.csv files, the run-5
hand-read file and benchmark/realrepo/holdout.csv.

## Verified
- **All 22 hand-confirmed catches are FAIL** (stripe@v0.14.1 included).
- Refactor FAILs: the same 2 as before (fivetran_log@v2.4.0-a1, netsuite@v1.7.0): **no new false alarm**.
- Regression check (benchmark/realrepo/check_regression.py): 13 of 13 as expected.
- Bug outcomes: FAIL 31 -> 33, PASS 27 -> 28, not checked 15 -> 12. Refactors: PASS 19 -> 20, not checked 22 -> 21, FAIL 2 -> 2.
- Outcome changes vs run 6 (5): stripe@v0.14.1 PASS -> FAIL (the catch restored by PR #6); quickbooks@v0.5.3 (tune half) "not exercisable" ->
  FAIL (the synthesised 'Accounts Payable' row: `quickbooks__balance_sheet` has 95 rows instead of 0); intercom@v0.9.1 (tune), intercom@v1.1.0
  (refactor) and zendesk@v0.8.1 (holdout) "not exercisable" -> PASS (the synthesised value reached the change; no difference).

## Hand-read of the new FAIL
quickbooks@v0.5.3: the release note's bug is duplicate rows from a cross join on accounts of a type (more than one record). The finding shows the
model changes once an Accounts Payable account exists, which is the precondition, but not the duplication itself. Reading: **unclear** (plausibly
related), not a confirmed catch. So the confirmed count stays **22 of 63** (holdout half: 9 of 32 checked; tune half: 13 of 31).

## What this means
exercise-synthesis makes the tool honest and reaches more changes (4 "not exercisable" rows now run), but on these packages it adds no confirmed catch.
The next step targets the duplication class directly: two rows with the tested value (the fan-out generator, next PR).
