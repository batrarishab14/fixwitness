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
