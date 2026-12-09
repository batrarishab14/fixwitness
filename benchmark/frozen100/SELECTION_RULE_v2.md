# Frozen real-commit benchmark (100 cases): selection rule v2

Owner choice (card answered 9 Dec 2026, 04:21 UTC): "Widen rule, all history". This v2 replaces
the eligibility and window parts of SELECTION_RULE.md. It is committed and frozen BEFORE any
replay. Anything in v1 not listed here still applies.

## Repositories (10, fixed)

dbt-labs/dbt-utils, calogica/dbt-expectations, dbt-labs/dbt-audit-helper, calogica/dbt-date,
elementary-data/elementary, dbt-labs/dbt-codegen, dbt-labs/dbt-external-tables, fivetran/dbt_github,
fivetran/dbt_salesforce, EqualExperts/dbt-unit-testing (replaces brooklyn-data/dbt_unit_testing,
unreachable; recorded in MINING_RESULT_2026-12-09.md).

## Window

Default branch, full first-parent history, commit dates from 2019-01-01 to 2026-11-30 inclusive.

## Eligibility

- Any first-parent commit, merge commits allowed. The original is its first parent.
- Changes 1 to 5 `.sql` files under `models/` or `macros/`, with at least one outside
  `integration_tests/`.
- Subject not matching bump|dependabot|changelog|release v|version.
- Hash not in `exclude.txt` (fragments from realrepo, upstream_fixes, refactor-audit).

## Strata (v2)

- **Fix**: the subject matches `\b(fix|fixes|fixed|bug|regression|incorrect|wrong|revert)\b`
  (case-insensitive). Ground truth = the PR or commit text, checked by a blind reviewer (see v1).
- **Control**: the subject matches `\b(refactor|cleanup|clean up|rename|simplify|style|format|reorgani[sz]e|no functional)\b` and no fix word
  in the subject. Ground truth = author's statement, labelled `claimed-no-change`.

## Order and quota

Per repo and stratum, sort by commit date ascending. Take the first 7 fix and first 3 control.
Shortfalls are reported, not filled. Target 70 + 30 = 100.

## Strict subset (reported as its own row)

The v1 cases (fix word in message AND issue link or revert; 5 fix, 14 control) are reported
as a separate row next to the full table, with no re-labelling.

## Run

Replay old = first parent, new = commit, same Jinja shim as benchmark/upstream_fixes, once,
untuned. Metrics: caught, missed, false alarms, each printed from a command run on the run day.
