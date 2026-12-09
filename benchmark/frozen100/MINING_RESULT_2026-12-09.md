# Mining result under the frozen rule (no fixwitness run)

Run 2026-12-09 with `mining/mine100.py` against read-only clones of 10 public repos.

Replacement: `brooklyn-data/dbt_unit_testing` was not reachable (git ls-remote failed), so
`EqualExperts/dbt-unit-testing` (reachable, dbt unit tests) was used as the 10th repo. Recorded
here before any run; the list in SELECTION_RULE.md is otherwise unchanged.

`exclude.txt` holds 449 hash fragments taken from realrepo/candidates.csv, upstream_fixes
files and refactor-audit results. `realrepo/holdout.csv` was NOT opened (its filename matched
a glob once in a grep attempt; the command was denied and nothing was read).

## Strict rule (as frozen): eligible candidates per repo

| repo | fix | control |
|---|---|---|
| dbt-utils | 4 | 1 |
| dbt-expectations | 0 | 0 |
| dbt-audit-helper | 0 | 0 |
| dbt-date | 0 | 1 |
| elementary | 1 | 4 |
| dbt-codegen | 0 | 0 |
| dbt-external-tables | 0 | 1 |
| dbt_github | 0 | 0 |
| dbt_salesforce | 0 | 0 |
| dbt-unit-testing | 0 | 7 |
| **total** | **5** | **14** |

Target was 70 fix + 30 control. The strict rule reaches 19 of 100.

## Why it is short

- The fix stratum requires a `fix(es)/closes/resolves #N` reference in the commit message.
  Squash-merge subjects normally carry only `(#PR)`, which is not an issue link.
- Merge commits (two parents) are excluded by the rule; the Fivetran packages (dbt_github,
  dbt_salesforce) appear to merge by merge commit, so they yield 0.
- Loose comparison (fix word in subject only, same other filters): fix 37, control 36 across
  the same repos. Files: `mining/eligible_loose_subject_fix.csv`. Not used for any run.

## Status

No case has been replayed and no fixwitness number has been produced. The rule is not changed
here. Changing it needs an owner decision (see the decision card in the thread).
