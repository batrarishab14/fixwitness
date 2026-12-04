# SCAN-1 findings: fixwitness on open pull requests of Fivetran dbt packages

Private report for the owner. Nobody outside this repository was contacted or notified.

## Summary

- Pull requests run: 62 (14 packages). Outcomes: **21 PASS, 20 FAIL, 21 not checked**.
- FAILs classified: intended change: 12, not-a-bug: 4, unclear: 3, intended change / test-data artifact: 1.
- **Confirmed real regressions: 0.** No FAIL met the bar (an exact input, numbers that differ, and a difference the PR does not describe). Three FAILs are unclear, not confirmed (jira@pr114, workday@pr39, workday@pr45).
- Not checked (21): no compiled SQL change: 6, dbt compile/parse/seed/deps error: 6, not exercisable by the sample: 3, original failed on all inputs: 3, no sample for a source: 1, new model, no original: 1, seeds read from an unset schema: 1.
- After-freeze set: `benchmark/realrepo/after_freeze.csv` has only its header row on main and on every branch I looked at, so there was nothing to run. **Catches versus misses on it: not measured.**

## What I could not do or verify

- GitHub API and web pages of other repositories are blocked here, so PR **titles, descriptions, draft state and open/closed state were not read**. "Title" below is the PR head's last commit subject; the description column is the PR's commit subjects (`open_prs.csv`, column `changelog`) plus the diff.
- "Open" is inferred: a `refs/pull/N/merge` ref exists (GitHub keeps it for open, mergeable PRs). PRs with merge conflicts are missed, and some stale PRs (for example fivetran_log #35, #59, #62; jira #58, #94) may be closed but still have the ref. `.sql` under `models/` or `macros/` changed in all 62 (`git diff --name-only <merge-base> <head>`); the direction is merge-base = original, PR head = change.
- Runs happen on GitHub Actions (Postgres, dbt deps allowed); dbt deps is blocked in this sandbox, so I **did not replay anything locally**. The proofs are on branch `study-results-scan1-run42`. A first run of the same 62 rows (run 46692664105) finished but its results were overwritten by another branch's run, so this report uses the second run only.
- Classification reads the diff of the changed models and the commit subjects. I did not run the PR's own tests and did not check whether an intended change is correct. "intended" means the PR text or diff says it, not that it is right.

## FAIL table

Replay: `git fetch origin study-results-scan1-run42` then `fixwitness replay <proof path>` (the proof records the CI runner's clone path, so a replay needs that package cloned there and a Postgres warehouse; not run here). Re-run in CI: `gh api -X POST repos/batrarishab14/fixwitness/actions/workflows/study.yml/dispatches -f ref=claude/scan1-open-prs -f inputs[only]=<id>`.

| Package | PR and head commit subject | Verdict | Classification | Smallest input (from the proof) | Proof (branch study-results-scan1-run42) | Confidence | Why |
|---|---|---|---|---|---|---|---|
| dbt_fivetran_log | #35 bq seeds | FAIL (50 diffs) | intended change | On the sample as given, in `fivetran_log__schema_changelog`, column `unique_schema_change_key` appears. | `study-4/study-out/runs/fivetran_log@pr35/out/integration_tests_dbt_project/proof.json` | high | PR adds `unique_schema_change_key` and makes the model incremental (diff of `fivetran_log__schema_changelog.sql`); the finding is that new column. Old PR (merge ref still present). |
| dbt_google_ads | #105 Partition ad group criteria by ad group and join keywords on it | FAIL (4 diffs) | intended change / test-data artifact | If `ad_group_id` is the number 0, in `google_ads__keyword_report`, `type` for 'test.fw_compiled' changes from 'KEYWORD' to empty (and 3 more cells). | `study-0/study-out/runs/google_ads@pr105/out/integration_tests_dbt_project/proof.json` | medium | PR title says it joins keywords on ad group (new `stats.ad_group_id = criterions.ad_group_id`). The generated input sets only the stats `ad_group_id` to 0, so the new join key no longer matches: keyword fields become empty. Inconsistent input, consequence of the described join. |
| dbt_hubspot | #146 new changes to bring in unsubscribes, new docs, updated schema | FAIL (50 diffs) | intended change | If the file is tables as given, in `hubspot__contact_lists`, columns `total_unsubscribes`, `total_unique_unsubscribes` disappear. | `study-7/study-out/runs/hubspot@pr146/out/integration_tests_dbt_project/proof.json` | medium | Commit "new changes to bring in unsubscribes" and diff move `unsubscribes` out of the default email metrics and into new `total_unsubscribes` logic in `hubspot__contacts`/`contact_lists`; columns change by design. Not checked: whether any user-facing column is lost without a note. |
| dbt_jira | #114 regen docs, update schema, CHANGELOG | FAIL (10 diffs) | unclear (needs maintainer-side look) | If two `issue` rows of the same group have `_fivetran_deleted` = 'FALSE' and 'false', in `jira__daily_issue_field_history`, the output has 184 rows instead of 183; a new row for '2020-12-10' appears. | `study-4/study-out/runs/jira@pr114/out/integration_tests_dbt_project/proof.json` | low | Commit "Calendar spine optimizations" adds `int_jira__calendar_spine`. Output differs by one row only when two issue rows of one group differ in `_fivetran_deleted` case (`FALSE` vs `false`). Mixed-case booleans are probably invalid input, but the PR does not describe it and I did not read the model logic that causes it. |
| dbt_jira | #190 update_changelog | FAIL (50 diffs) | intended change | If `id` is the number 0, in `jira__daily_issue_field_history`, `sprint_name` for '2020-11-10' changes from 'Sample Sprint 2, Sample Sprint 2' to 'Sample Sprint 2' (and 30 more cells). | `study-6/study-out/runs/jira@pr190/out/integration_tests_dbt_project/proof.json` | high | Diff adds `order_multiselect_history` with the comment "keep one record per value per timestamp so duplicate syncs don't get double-counted"; finding is `Sample Sprint 2, Sample Sprint 2` -> `Sample Sprint 2`, i.e. that dedup. |
| dbt_quickbooks | #226 Merge upstream 1.12.0 into the cash-flow sign fix | FAIL (50 diffs) | intended change | If the file is tables as given, in `quickbooks__cash_flow_statement`, `cash_converted_ending_period` changes from -150.0 to 150.0 (and 21 more cells). | `study-0/study-out/runs/quickbooks@pr226/out/integration_tests_dbt_project/proof.json` | high | Commit "fix: correct noncash asset signs in cash flow statements"; finding flips sign of `cash_converted_ending_period` (-150 -> 150). The PR also adds its own expected-values seed (`cash_flow_signs_expected.csv`). |
| dbt_salesforce | #100 Generate dbt docs and update CHANGELOG.md via GitHub Actions | FAIL (50 diffs) | not-a-bug (test harness artifact) | If the file is tables as given, the fix fails (fixwitness.sqlrun: query failed: UndefinedColumn: column "_fivetran_deleted" does not exist) while the original runs. | `study-1/study-out/runs/salesforce@pr100/out/integration_tests_dbt_project/proof.json` | medium | Head query fails on the sample as given: column `_fivetran_deleted` does not exist. The study restores the base version of seed CSVs the PR changed, so the PR's new source columns are absent in the sample. It does show the PR requires new source columns; whether users without them break was not checked. |
| dbt_salesforce | #92 Fix negative day counts, 100x forecast amounts and win percent for own | FAIL (3 diffs) | intended change | If a `sf_opportunity_data` row has an empty `is_deleted`, in `salesforce__opportunity_enhanced`, `days_since_created` for '2019-04-04T18:47:01' changes from -2905 to 2905. | `study-3/study-out/runs/salesforce@pr92/out/integration_tests_dbt_project/proof.json` | high | Title: "Fix negative day counts, 100x forecast amounts and win percent for owners with no losses". Finding: `days_since_created` -2905 -> 2905, the described negative-day fix. |
| dbt_salesforce | #93 Generate dbt docs and update CHANGELOG.md via GitHub Actions | FAIL (50 diffs) | not-a-bug (test harness artifact) | If the file is tables as given, the fix fails (fixwitness.sqlrun: query failed: UndefinedColumn: column "AccountNumber" does not exist) while the original runs. | `study-4/study-out/runs/salesforce@pr93/out/integration_tests_dbt_project/proof.json` | medium | Same as salesforce@pr100: column `AccountNumber` does not exist in the restored base sample; the PR adds `get_history_columns` macros and new seed columns. |
| dbt_salesforce | #99 Generate dbt docs and update CHANGELOG.md via GitHub Actions | FAIL (50 diffs) | not-a-bug (test harness artifact) | If the file is tables as given, the fix fails (fixwitness.sqlrun: query failed: UndefinedColumn: column "_fivetran_deleted" does not exist) while the original runs. | `study-5/study-out/runs/salesforce@pr99/out/integration_tests_dbt_project/proof.json` | medium | Same as salesforce@pr100 (`_fivetran_deleted` missing in base sample). |
| dbt_shopify | #177 fix: sum sale and capture per order before joining in the GraphQL cust | FAIL (1 diffs) | intended change | If `kind` is 'capture', in `shopify_gql__customer_emails`, `avg_order_value` for 'bea81c1795a612d8fc3a232b156467aa' changes from 99.985 to 199.97. | `study-0/study-out/runs/shopify@pr177/out/integration_tests_dbt_project/proof.json` | high | Title: "sum sale and capture per order before joining in the GraphQL customer rollups". Finding: `avg_order_value` 99.985 -> 199.97 for an order with a sale and a capture, the described de-duplication. |
| dbt_shopify | #193 Generate dbt docs and update CHANGELOG.md via GitHub Actions | FAIL (50 diffs) | intended change | If the file is tables as given, in `shopify__order_lines`, `subtotal_net_refunds` for 5699743678561 changes from empty to 4.4 (and 2 more cells). | `study-3/study-out/runs/shopify@pr193/out/integration_tests_dbt_project/proof.json` | high | Commit "Fix REST line subtotals using allocated discounts and refunds"; finding is `subtotal_net_refunds` changing from empty to 4.4. |
| dbt_stripe | #162 Fix refund fan-out in line_item_enhanced and reactivation/new classifi | FAIL (3 diffs) | intended change | If `amount` repeats the value of another row (21), in `stripe__line_item_enhanced`, `line_item_index` changes from 2 to 1 (and 1 more cell). | `study-5/study-out/runs/stripe@pr162/out/integration_tests_dbt_project/proof.json` | medium | Title: "Fix refund fan-out in line_item_enhanced and reactivation/new classification in the MRR report". Finding (`line_item_index` 2 -> 1 when `amount` repeats) comes from the new per-charge refund aggregation. Not checked: that the index change is the intended effect. |
| dbt_stripe | #174 Add PR number to .changes entry | FAIL (3 diffs) | intended change | If the file is tables as given, in `stripe__customer_overview`, the output has 13 rows instead of 18; the row for 'cus_IzaB1l1LWzI6DZ' is missing. | `study-3/study-out/runs/stripe@pr174/out/integration_tests_dbt_project/proof.json` | medium | Commit "Roll up transactions without a customer into one row per source"; finding: 13 rows instead of 18 on the sample, i.e. the roll-up. Not checked: that the row for `cus_IzaB1l1LWzI6DZ` (reported missing) should be rolled up. |
| dbt_workday | #39 Generate dbt docs and update CHANGELOG.md via GitHub Actions | FAIL (50 diffs) | unclear (needs maintainer-side look) | If a `workday_organization_role_data` row has an empty `organization_id`, in `workday__organization_overview`, the output has 2 rows instead of 3; the row for '9378b36dabd94cc391ef5392166aa00e' is missing. | `study-4/study-out/runs/workday@pr39/out/integration_tests_dbt_project/proof.json` | low | PR adds `as_of_effective_date` and a "deduplicate" CTE (partition by worker, position, organization_id) in `stg_workday__worker_position_organization`. With an empty `organization_id` in `workday_organization_role_data`, `workday__organization_overview` has 2 rows instead of 3. The PR titles ("PR fixes", "Seed parse fixes") do not describe this and I did not trace the causal model. |
| dbt_workday | #45 Generate dbt docs and update CHANGELOG.md via GitHub Actions | FAIL (50 diffs) | unclear (needs maintainer-side look) | If a `workday_organization_role_data` row has an empty `organization_id`, in `workday__organization_overview`, the output has 2 rows instead of 3; the row for '9378b36dabd94cc391ef5392166aa00e' is missing. | `study-7/study-out/runs/workday@pr45/out/integration_tests_dbt_project/proof.json` | low | Same finding as workday@pr39 (same branch family, adds "Ignore far-future start dates in the daily history spine"). |
| dbt_xero | #80 Update CHANGELOG | FAIL (50 diffs) | intended change | If the file is tables as given, in `xero__balance_sheet_report`, the output has 190 rows instead of 169; a new row for '2026-02-01' appears. | `study-5/study-out/runs/xero@pr80/out/integration_tests_dbt_project/proof.json` | medium | Diff comment: "Derive the fiscal year from each report month (date_month) rather than from current_date"; finding: 190 rows instead of 169 (a new 2026-02-01 row), consistent with that rewrite. Not checked: whether the extra rows are correct. |
| dbt_zendesk | #294 Generate dbt docs and update CHANGELOG.md via GitHub Actions | FAIL (4 diffs) | not-a-bug (invalid input) | If `field_name` is 'periodic_update_time', the fix fails (fixwitness.sqlrun: query failed: InvalidTextRepresentation: invalid input syntax for type json) while the original runs. | `study-6/study-out/runs/zendesk@pr294/out/integration_tests_dbt_project/proof.json` | medium | PR adds `periodic_update_time` to the SLA metrics. The generated input sets `field_name` to that value with non-JSON `value`, so the new code path fails on JSON parsing (`invalid input syntax for type json`). Real values for that field were not checked. |
| dbt_zendesk | #305 Generate dbt docs and update CHANGELOG.md via GitHub Actions | FAIL (50 diffs) | intended change | If the file is tables as given, in `zendesk__ticket_summary`, `unreplied_ticket_count` for 'test.fw_compiled' changes from 0 to 3. | `study-1/study-out/runs/zendesk@pr305/out/integration_tests_dbt_project/proof.json` | high | Diff changes `total_agent_replies < 0` to `= 0` in `zendesk__ticket_summary` (a fix); finding `unreplied_ticket_count` 0 -> 3. |
| dbt_zuora | #47 Fix is_currently_subscribed and account joins in int_zuora__account_en | FAIL (50 diffs) | intended change | If the file is tables as given, in `zuora__account_overview`, `is_currently_subscribed` changes from 'true' to 'false' (and 10 more cells). | `study-4/study-out/runs/zuora@pr47/out/integration_tests_dbt_project/proof.json` | high | Title: "Fix is_currently_subscribed and account joins in int_zuora__account_enriched"; finding: `is_currently_subscribed` true -> false on 11 cells, from the coalesce and join-source change. |

## PASS and not-checked rows

| id | outcome | detail |
|---|---|---|
| fivetran_log@pr205 | not checked | not exercisable with this data: no input reaches what the change touched ('alter_table', 'change_schema_config |
| fivetran_log@pr209 | PASS | - |
| fivetran_log@pr59 | not checked | no sample for the dbt source(s) fivetran_log.connector_type: put a CSV named after each table in the project's |
| fivetran_log@pr62 | not checked | not exercisable with this data: no input reaches what the change touched ('alter_table', 'change_schema_config |
| google_ads@pr107 | not checked | no dbt model's compiled SQL changed between the two versions |
| google_ads@pr110 | PASS | - |
| hubspot@pr223 | not checked | no dbt model's compiled SQL changed between the two versions |
| hubspot@pr228 | PASS | - |
| hubspot@pr234 | PASS | - |
| hubspot@pr238 | PASS | - |
| jira@pr185 | PASS | - |
| jira@pr197 | not checked | no dbt model's compiled SQL changed between the two versions |
| jira@pr202 | not checked | `dbt compile` failed in integration_tests: [ERROR]: Encountered an error: / Runtime Error / Compilation Error  |
| jira@pr58 | PASS | - |
| jira@pr94 | PASS | - |
| marketo@pr61 | not checked | no valid input could be compared (the original failed on all of them: fixwitness.sqlrun: query failed: Duplica |
| marketo@pr66 | not checked | no valid input could be compared (the original failed on all of them: fixwitness.sqlrun: query failed: Duplica |
| netsuite@pr158 | not checked | the changed models (netsuite2__cash_flow) are new: there is no original to compare |
| netsuite@pr189 | PASS | - |
| netsuite@pr202 | not checked | not exercisable with this data: no input reaches what the change touched ('acctpay', 'acctrec', 'bank' and 13  |
| netsuite@pr217 | not checked | no dbt model's compiled SQL changed between the two versions |
| quickbooks@pr231 | PASS | - |
| quickbooks@pr233 | PASS | - |
| quickbooks@pr235 | PASS | - |
| salesforce@pr90 | not checked | the sources read the seeds from schema zz_dbt_catherine, which no variable sets (in integration_tests/dbt_proj |
| shopify@pr180 | PASS | - |
| shopify@pr185 | not checked | `dbt compile` failed in integration_tests: [ERROR]: Encountered an error: / Runtime Error / Compilation Error  |
| stripe@pr150 | PASS | - |
| stripe@pr151 | not checked | `dbt seed` failed in integration_tests: [ERROR]: in seed discount_data_postgres (seeds/discount_data_postgres. |
| stripe@pr168 | PASS | - |
| stripe@pr169 | PASS | - |
| stripe@pr170 | not checked | no dbt model's compiled SQL changed between the two versions |
| stripe@pr171 | PASS | - |
| stripe@pr173 | PASS | - |
| workday@pr41 | PASS | - |
| workday@pr44 | PASS | - |
| xero@pr24 | not checked | `dbt deps` failed in integration_tests: [ERROR]: Encountered an error: / Internal Error / Error checking out s |
| xero@pr73 | not checked | no dbt model's compiled SQL changed between the two versions |
| zendesk@pr260 | not checked | no valid input could be compared (the original failed on all of them: fixwitness.sqlrun: query failed: Undefin |
| zendesk@pr283 | not checked | `dbt parse` failed in integration_tests: [ERROR]: Encountered an error: / Compilation Error in model zendesk__ |
| zendesk@pr298 | not checked | `dbt compile` failed in integration_tests: [ERROR]: Encountered an error: / Runtime Error / Compilation Error  |
| zendesk@pr304 | PASS | - |

## Reading

- The 20 classified FAILs are mostly the PR doing what it says, found on the sample. That is expected on feature and fix PRs, and shows fixwitness can describe the change but not whether it is right.
- Worth the owner's attention, only as questions for a maintainer if the owner decides: workday@pr39/pr45 (empty `organization_id` drops an organization from `workday__organization_overview` after the dedupe CTE) and jira@pr114 (one extra row with mixed-case `_fivetran_deleted`). Neither is confirmed.
- Source: `study-results-scan1-run42/results.csv` (one row per id), `benchmark/realrepo/open_prs.csv`.
