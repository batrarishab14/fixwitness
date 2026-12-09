# Frozen real-commit benchmark (100 cases): selection rule

Written and committed BEFORE any fixwitness run on any case. Changing this rule after a run
invalidates the benchmark; a new one would need a new name and a new freeze.

## Question

On real data-code commits from public repositories that we did not write, does fixwitness
(a) report a difference where upstream later confirmed a wrong-output bug (catch rate), and
(b) stay silent where upstream made a change its author called behaviour-neutral (false alarms)?

## Repositories (10 required; fixed list)

Public, cloned read-only with full history (blobs fetched lazily):

1. dbt-labs/dbt-utils
2. calogica/dbt-expectations
3. dbt-labs/dbt-audit-helper
4. calogica/dbt-date
5. elementary-data/elementary
6. dbt-labs/dbt-codegen
7. brooklyn-data/dbt_unit_testing
8. dbt-labs/dbt-external-tables
9. fivetran/dbt_github (family: Fivetran; kept as one repo)
10. fivetran/dbt_salesforce (family: Fivetran)

A repo that yields fewer than 10 eligible candidates under the window is dropped and the next
name on this list (added before the run) is used. No other repo may be added.

## Window

Default branch, first-parent history, commits dated 2023-01-01 to 2026-11-30 inclusive.
Fivetran commits already used in `benchmark/realrepo` are excluded by commit hash (see
`exclude.txt`, written before the run).

## Eligibility (all must hold)

- The commit is on the first-parent line (merge or squash commit), and has exactly one parent
  (not a merge with several parents, to keep the original unambiguous).
- It changes at least one `.sql` file under `models/` or `macros/`, and at most 5 such files.
- It changes no file under `integration_tests/` only (test-only commits are out).
- Its subject or body is not a version bump, dependency bump or changelog-only change.
- Its hash is not in `exclude.txt` (cases already used in upstream_fixes, refactor-audit,
  realrepo, PR 103 or any earlier benchmark).

## Two strata, fixed in advance

- **Fix stratum (70 cases).** Subject or body matches
  `\b(fix|fixes|fixed|bug|regression|incorrect|wrong|revert)\b` (case-insensitive) AND the
  commit names an issue (`#N` after "fix", "fixes", "closes", "resolves", "close" or
  "resolve") OR is a revert commit (subject starts with "Revert"). Ground truth is the linked
  issue or revert, not our reading.
- **Control stratum (30 cases).** Subject or body matches
  `\b(refactor|cleanup|clean up|rename|simplify|style|format|reorgani[sz]e|no functional)\b`
  and contains none of the fix words above. Ground truth is the author's own statement; these
  are labelled `claimed-no-change`, not verified.

## Ordering and per-repo quota (the "first N" rule)

Within each repo and stratum, sort eligible commits by commit date ascending, oldest first.
Take the first 7 fix-stratum and the first 3 control-stratum commits per repo. If a repo has
fewer, take all it has and record the shortfall. Total target = 100 when all 10 repos fill
their quota. The shortfall is reported, not made up.

## Labels and blind review

- Each case gets `truth` = `bug` (fix stratum) or `no-change-claimed` (control stratum), and the
  upstream link (issue or revert URL, or the commit URL) in `cases.csv`.
- A second reviewer who has not seen the first labels, reads only the commit message, the
  linked issue text, and the diff, and answers: does the upstream text say output changed?
  yes / no / unclear. Disagreements are listed, not resolved silently.

## What is run and how

- Replay: old = parent commit, new = commit, same SQL/Jinja files, the same Jinja shim used in
  `benchmark/upstream_fixes`, run once, untuned, with fixwitness at the commit currently on
  main. No setting is changed after seeing results.
- Metrics: caught (fix-stratum cases where fixwitness reports a difference), missed,
  false alarms (control-stratum cases where it reports a difference). Each number is printed
  from a command run on the replay day, and labelled `untuned`.
- Any new bug found while doing this must pass a duplicate check (NEW / DUPLICATE / FIXED /
  UNSURE with links) before it is called a find.
- Misses are listed. Any fix is a separate, labelled tuned change in a draft PR and does not
  change the untuned table.
