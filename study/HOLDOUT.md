# Held-out split of the real bug fixes (fixed 28 Nov 2026, before any accuracy tuning)

`benchmark/realrepo/holdout.csv` assigns each of the 71 bug-fix candidates (run 5's list) to `tune` or `holdout`. Whole packages go to
one half, so a package's code and seeds never inform both; packages were shuffled with seed 20261128 and assigned largest-first to
the smaller half. The commit that adds this file predates any work on precondition synthesis (plan item A2); its date is the evidence.

Baseline (run 5, hand-read): tune 36 candidates, 31 checked, 13 confirmed catches (42%); holdout 35 candidates, 32 checked,
9 confirmed catches (28%).

Rules: tune generators only on `tune`; report both halves every time, holdout first; never move a candidate between halves.
Caveat: the holdout is not fully unseen. Four misses in it were hand-diagnosed before the split (zendesk@v0.8.1, zendesk@v1.0.1,
zendesk@v1.5.1, fivetran_log@v0.6.4: the seeds lack the needed rows). Bug fixes released after the freeze (after_freeze.csv) are the
truly unseen set.
