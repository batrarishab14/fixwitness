# Study run 6 (28 Nov 2026) compared with run 5

Run 6 = GitHub run 46174073293, branch results `study-results-run19`, on main 64ff597 (migration profile, robustness findings, exercise check,
memory fix). Run 5 = the published run (benchmark/realrepo/runs/run5). Same candidate list, 116 rows now (run 5 had 110: six candidates never ran
because jira@v1.10.3 killed the runner).

## Verified (computed from the two results.csv files and the run-5 hand-read file)
- All 6 formerly unrunnable candidates ran: jira@v1.10.3 PASS, pendo@v1.4.0 PASS, zendesk@v0.18.1 PASS, quickbooks@v0.5.1 FAIL (unclear, see
  STATUS note), fivetran_log@v2.1.0 and shopify_source@v0.15.0 "no compiled SQL changed".
- Among the 110 shared candidates only 14 changed outcome: 13 PASS -> "not exercisable with this data" (the check merged in PR #3 turning a silent PASS into an
  honest "no input reaches what the change touched"; none of the 13 was a FAIL) and 1 FAIL -> PASS.
- Refactors: the same 2 FAILs as run 5 (fivetran_log@v2.4.0-a1, netsuite@v1.7.0); **no new refactor FAIL** (no new false alarm).
- Of the 22 hand-confirmed catches of run 5, **21 are still FAIL**. **Lost: stripe@v0.14.1.**

## The lost catch (a bug in my own change, found by this run)
stripe@v0.14.1 was caught in run 5 because `quantity = 0` makes the fixed query fail with a division by zero where the original ran. The robustness rule
(a data change that only CRASHES on malformed text is a review finding, not a failure) filed that input under its category, `numeric-format`, and demoted it.
Zero is not malformed text. Fix (this branch): an input is demoted only if its value does not fit its column (a whole number in an integer column,
a decimal in a numeric one); `quantity = 0` fits, so the crash stays a failure. A regression test fails without the rule and passes with it.
Re-measured on the real study after the fix was merged (GitHub run 46191429535, main 2c88277, only=stripe@v0.14.1,fivetran_log@v1.4.1, results on
branch study-results-only): **stripe@v0.14.1 is FAIL again** (`quantity` = 0: DivisionByZero in the fixed query, 1 difference) and fivetran_log@v1.4.1 is FAIL (7 differences).
So all 22 hand-confirmed catches of run 5 are kept. A full study re-run on the final code has NOT been done; this confirms only these two candidates.

## What is NOT claimed
No new catch rate: the new FAIL (quickbooks@v0.5.1) is unclear against its release note, so the confirmed count stays 22 of 63 checked. The 13 "not exercisable"
rows are not misses or catches; they are cases the data could not test. Numbers of "not checked" rose because of them and because of the 4 refactors that now run.
