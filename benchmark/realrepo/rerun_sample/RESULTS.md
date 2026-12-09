# Re-run on a written sample of the real dbt candidates (9 Dec 2026)

Run once, untuned, on 9 Dec 2026. Everything below was produced by `run_sample.py` in this folder; raw rows are in
[run_2026-12-09/results_sample.csv](run_2026-12-09/results_sample.csv), the log in [run_2026-12-09/run.log](run_2026-12-09/run.log),
and each candidate's summary, report and log in `run_2026-12-09/proofs/`.

## What was run

- **Sample rule (written before the run):** rows of [../candidates.csv](../candidates.csv) in file order, row index `i` (0-based)
  with `i % 20` in {1, 6, 11, 16}. That is **43 candidates**: 26 in scope (labels `wrong-data`, `crash-on-data`,
  `refactor`) and 17 out of scope (`out:*`, `duplicate`), all reported.
- **Command:** as in PROTOCOL.md, `fixwitness check --base <commit> --no-attacks --warehouse postgres://…`, with bug fixes run
  in the bug's direction and refactors parent → commit (`run_study.py` rules, unchanged).
- **Warehouse:** PostgreSQL 16.15 (local cluster in the sandbox), dbt-core 1.11.17, dbt-postgres 1.11.0, dbt-duckdb 1.11.1
  installed for the sandbox. Four candidates in parallel, 1500 s cap per candidate (none reached it; the longest took 650 s).
- **Versions of fixwitness:** main at d07fa56, which includes PR 114 (the dbt mode finds the `models/` folder of a package
  whose integration-test project has no `models/`; seed CSVs become sample tables when dbt is not installed). PR 114 was a
  tuned change made on 9 Dec, before this run; nothing in fixwitness was changed during the run.
- **Dependencies (git-sourced, not hub):** hub.getdbt.com is blocked in the sandbox. Each candidate's hub packages were
  resolved to GitHub tags that satisfy every requested range (`hubless_deps.py`) and copied into `dbt_packages/` of each
  side (base and head) as a commit of a temporary clone, so fixwitness does not run `dbt deps`. Every candidate's
  vendored packages and tags are in the `vendored_packages` and `vendored_tags` columns of the CSV.
  The read-only package clones were never checked out or changed: each candidate ran in its own `git clone --shared`.

## Coverage (43 candidates)

| Coverage | Count |
|---|---|
| verdict (PASS or FAIL) | 25 |
| inconclusive (ran, no verdict) | 17 |
| unreachable deps | 1 |
| setup failed (clone, checkout, deps) | 0 |

In scope (26):

| Set | Candidates | FAIL | PASS | Not checked |
|---|---|---|---|---|
| bug, wrong-data | 15 | 8 | 3 | 4 |
| bug, crash-on-data | 1 | 0 | 0 | 1 |
| refactor | 10 | 1 | 5 | 4 |

Not checked, in scope (9): 3 `no dbt model's compiled SQL changed` (iterable@v1.6.2, workday@v1.0.1, zendesk_source@v0.15.0);
`jira@v1.10.3` (the original failed on every input); `zendesk@v1.9.0-a3` (the original failed: the query for `assignee_id` found no such column in the sample); `zendesk@v0.14.0` and `zendesk@v0.25.0-a1` (no input reaches what the change touched);
`google_play_source@v0.3.1` (no sample for its sources); `klaviyo@v0.4.2` (its sources read the seeds from a schema no variable sets).

Out of scope (17): 4 FAIL, 4 PASS, 9 not checked (including `ad_reporting@v1.0.2-v1.0.3`, unreachable: no GitHub repository
found for the hub package `fivetran/twitter_ads`).

## Bug fixes: what the FAILs match

Caught = verdict FAIL. I read the 8 in-scope bug FAILs against the release text in [../candidates.csv](../candidates.csv) (a quick
read by the author of this run, not the two-reader inspection the protocol uses for the headline numbers, so treat it as provisional):

- Clear match with the release text: `quickbooks@v0.5.2` (`transaction_id` disappears; the release restores it),
  `shopify_source@v0.8.3` (`metafield_reference` lowercased).
- Plausible: `quickbooks@v0.17.1` (balance sheet rows for a period with no revenue lines), `zuora@v0.3.2` (multicurrency flag).
- Not matched to the note (the difference is in another column or model than the note names): `github@v0.5.1`
  (`sum_days_issue_open` changes in the 7th significant digit; the note is about `url_link`), `jira@v1.3.1`
  (`jira__daily_issue_field_history` columns; the note is about `jira__issue_enhanced`), `sage_intacct@v0.5.0`
  (row count on a special string; the note is about the date spine), `shopify@v0.13.2` (`shopify__daily_shop` fulfilment
  columns; the note is about `shopify__customers`).

Missed (PASS): `fivetran_log@v0.7.2` (duplicated rows), `marketo@v0.9.1` (duplicate `lead_id`), `quickbooks@v0.12.2`
(`sales_item_account_id`).

So on the 11 checked in-scope bug fixes: 8 FAIL (73%), of which 2 match the note clearly and 2 more plausibly; 4 FAIL do not
match the note. The 4 not-matched FAILs are not counted as catches until read.

## Refactors

Six in-scope refactors got a verdict: 5 PASS, 1 FAIL. The FAIL, `fivetran_log@v2.4.0-a1` (labelled "under the hood only"),
reports 12 rows instead of 16 in `fivetran_platform__audit_table` (the `this_connection` row is missing). The same difference was
hand-read as **real** in run 5 (`benchmark/realrepo/regression.csv`; the release was a speed-up, the final v2.4.0 adds a fix),
so it is not a new false alarm. `jira_source@v0.8.0` (out of scope, labelled `out:announced`) FAILs on the column added by the
announced schema change. False alarms among the in-scope refactors: 0 found.

## Limits of this run

- One run per candidate, seed 0, one Postgres server; the sample is 43 of 216 candidates (shards 1, 6, 11, 16 of 20), not the
  whole study. Results are not comparable with run 5 or 15 as a rate, only as a re-check on the same rule.
- 17 of 43 candidates are inconclusive, mostly because the sample's data does not reach the change, the original fails on the
  sample, or no compiled SQL changed. These are not counted as caught.
- Seed rules are as in PROTOCOL.md: for refactors the seed CSVs the commit changed are put back to the parent's; for bug fixes the parent's own data is the change.
- A git-sourced dependency tag may differ from the hub version each candidate was written against (the hub is blocked), so
  a difference in a vendored package is possible but was not checked; the tags are recorded per row.

## Post-run reclassification (9 Dec 2026, after the run; labels only, no candidate was re-run)

The table above is the run as it was counted. This section adds the reclassification of the 8 in-scope bug FAILs and the
one in-scope refactor FAIL, and the grouping of the inconclusive rows. The original table is unchanged.

Commands used (from `benchmark/realrepo/rerun_sample`, clones in `/tmp/rr/clones`, proofs in `run_2026-12-09/proofs`):

    git -C /tmp/rr/clones/<pkg> diff <parent> <commit> -- models macros        # the release's SQL change
    git -C /tmp/rr/clones/<pkg> diff <parent> <commit> -- integration_tests/dbt_project.yml   # config changed with it?
    PYTHONPATH=src python -m fixwitness replay <run>/out/integration_tests_dbt_project/proof.json  # the counterexample

Replay outputs: `run_2026-12-09/replay/`. Note on replay: for jira, sage_intacct, zuora, quickbooks and shopify the replay
printed `NOT REPRODUCED` with no problem listed. In `core.py` that means the proof id differed while every case status
matched, so the case-level evidence reproduced; the proof id itself did not (a replay-tool issue, not classified here).
For github the replay listed 10 cases as `unstable -> identical`.

| Candidate | Original (run) | Post-run class | Evidence |
|---|---|---|---|
| `quickbooks@v0.5.2` | FAIL, clear match | confirmed real change | `transaction_id` disappears; the release restores it |
| `shopify_source@v0.8.3` | FAIL, clear match | confirmed real change | `metafield_reference` lowercased; the release lowercases it |
| `quickbooks@v0.17.1` | FAIL, plausible | confirmed real change (mechanism matches the note) | diff: retained earnings now sums revenue and expense in one pass, the old code dropped periods with no revenue or expense lines; the sample's balance sheet loses `2025-05-01` (384 vs 480 rows). Config changed only in the version string. Replay: case statuses matched |
| `zuora@v0.3.2` | FAIL, plausible | likely real change (not yet tested with the variable fixed) | diff: the multicurrency flip in the models; `zuora__using_multicurrency` is unset in the sample on both sides; the commented `standardized_billing_model` flag has the same default on both sides, so no config confound found. Replay: case statuses matched |
| `github@v0.5.1` | FAIL, not matched | tool artifact (time-dependent) | `days_issue_open` uses `current_timestamp` (`int_github__issue_open_length.sql`); the difference is 0.0000115 days = 1 second, i.e. the two compiles ran a second apart. Replay: 10 of 10 listed cases `unstable -> identical` |
| `jira@v1.3.1` | FAIL, not matched | config confound (label/harness) | the commit changes `issue_field_history_columns` in `integration_tests/dbt_project.yml` from `['summary','components','team','project']` to `['team','assignee','labels','collaborators','quarter','project']`; the FAIL names exactly the columns that appear or disappear. The sprint code change was not what the FAIL shows |
| `shopify@v0.13.2` | FAIL, not matched | config confound (label/harness) | the commit comments out `shopify_using_fulfillment_event` and `shopify_using_all_metafields` (both `true` before); the FAIL's columns are the `count_fulfillment_*` fulfilment columns. The customer-tags code change is not what the FAIL shows |
| `sage_intacct@v0.5.0` | FAIL, not matched | config confound (label/harness) | the commit also changes `integration_tests/dbt_project.yml`: `column_types` for `gl_detail` (`entry_date: date`, `accounttitle`) and the schema variable. Both sides are not the same test of the spine change. Not attributed |

Result: of the 8 in-scope bug FAILs, 3 are confirmed real changes, 1 is likely real, 1 is a tool artifact and 3 are
config confounds (the commit changed integration-test config along with the code, so the pair is not a clean test of the
fix). The earlier "8 of 11 caught" is therefore **4 of 11 caught on a clean pair**, with the 3 confounded FAILs and the
replay-unstable one not counted. Misses (PASS): `fivetran_log@v0.7.2`, `marketo@v0.9.1`, `quickbooks@v0.12.2`, unchanged.

The one in-scope refactor FAIL, `fivetran_log@v2.4.0-a1`, has only a schema-name change in its config (`integration_tests`
`fivetran_platform_schema`), so it is not confounded. It is the same difference hand-read as real in run 5. Its class stays
**confirmed real change**.

Inconclusive rows, grouped by cause (17 in total: 7 + 4 + 3 + 3):

| Cause | Count | Candidates |
|---|---|---|
| Compiled SQL unchanged under the sample's config (the change sits behind a variable or model the sample does not build) | 7 | `iterable@v1.6.2`, `workday@v1.0.1`, `zendesk_source@v0.15.0` (in scope); `fivetran_log@v1.4.2`, `salesforce@v0.9.3`, `linkedin_source@v0.8.1`, `sage_intacct_source@v0.3.1` (out of scope) |
| The original fails on every sample input (the sample lacks a column the package reads) | 4 | `zendesk@v1.9.0-a3` (`assignee_id` missing), `pendo@v1.4.2` (`count_visitors_guideSeen` missing), `xero@v1.6.2` (`pivoted_tracking_categories.region` missing), `jira@v1.10.3` (no column named; cause not checked) |
| The sample does not reach the changed branch | 3 | `zendesk@v0.25.0-a1`, `zendesk@v0.14.0`, `stripe@v1.3.0-a2` (out of scope). `zendesk@v0.14.0` also logged a `dbt deps` refusal for its `integration_tests` project (its root `packages.yml` has a malformed `local: ../packages:` entry); the cause is not fully traced, and it is a possible harness gap |
| Sample setup: seeds, sources or model dependencies missing | 3 | `klaviyo@v0.4.2` (seeds read from a schema no variable sets), `google_play_source@v0.3.1` (no sample for its sources), `zendesk_source@v0.4.2` (model depends on a node `user_tag_data` that does not exist in that release) |

Cheap reductions were **not** made. Fixing the vendoring for `zendesk@v0.14.0` or adding the missing sample
columns would change the harness or the inputs, so it needs a second, labelled run. That run is not part of this count.
