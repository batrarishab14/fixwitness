# Frozen real-commit benchmark: selection rule v3 (frozen before any v3 replay)

Replaces v2 after v2 replayed 0 of 66 (adapter_macro hard errors, missing test models; see
REPLAY_PLAN.md). v2 results stay on record.

## Repositories (15, fixed)
The 10 from v1/v2 (dbt-utils, dbt-expectations, dbt-audit-helper, dbt-date, elementary,
dbt-codegen, dbt-external-tables, dbt_github, dbt_salesforce, dbt-unit-testing) plus
Datavault-UK/automate-dv, fivetran/dbt_zendesk, fivetran/dbt_jira, fivetran/dbt_hubspot,
fivetran/dbt_shopify. Read-only clones; no public repo is written to.

## Window
Default branch, first-parent, commit dates 2021-06-01 to 2026-11-30.

## Eligibility (all)
- One or more parents; the original is the first parent.
- Changes 1 to 5 `.sql` files under `models/` or `macros/`, at least one outside `integration_tests/`.
- Subject not matching bump|dependabot|changelog|release v|version.
- Replayable by construction: at least one changed file is a package model under `models/`
  (compiled inside the upstream integration project), OR a changed macro is called by a
  maintainer test model under `integration_tests/models/`.
- Not a previously used hash (exclude.txt).

## Strata
- Fix: subject matches `\b(fix|fixes|fixed|bug|regression|incorrect|wrong|revert)\b`.
- Control: subject matches the refactor/cleanup/rename/simplify/style/format list, and no fix word.

## Quota and order
Per repo and stratum, sort by commit date ascending. Take the first 6 fix and the first 2
control. Shortfalls are reported, not filled. The pool sets the total (see cases_v3.csv).

## Known bias (stated before the run)
The replayability criterion selects commits the harness can compile. Results apply to
replayable package changes, not to all data-code commits.

## Run
Real dbt-core 1.11.17 with dbt-duckdb 1.11.1, old (parent) and new (commit) compiled by dbt,
checked by sqlequiv (200 inputs, seed 1337). Untuned, once. Version recorded per case.
Hub packages are vendored from GitHub, unpinned (deviation recorded).
