# Work in progress, saved as patches (not yet applied to the code)

- `a2-fanout.patch`: plan item A2, first part (two rows share a value the SQL compares a column with, so a fan-out shows).
  Full suite passed with it (177 passed, 9 skipped). Waits for PR #8 (exercise-synthesis) to merge, then: `git am study/wip/a2-fanout.patch`,
  open a PR, and measure with a full study re-run (tune half first, then the held-out half, see study/HOLDOUT.md) before merging.
