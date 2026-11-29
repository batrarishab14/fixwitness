## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If `type` is 'a; "b"', in `google_ads__keyword_report`, `account_id` for '2021-01-12' changes from 2121450128 to empty (and 29 more cells). |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


`integration_tests`: commit `bfea2ac56bd6` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/index.html`, `docs/manifest.json` and 3 more. dbt project: changed `google_ads__keyword_report`; compared `google_ads__keyword_report`; SQL on warehouse; tables `ad_group_history_data` (ad_group_history_data.csv), `account_history_data` (account_history_data.csv), `keyword_stats_data` (keyword_stats_data.csv), `ad_group_criterion_history_data` (ad_group_criterion_history_data.csv), `campaign_history_data` (campaign_history_data.csv)

| Check | Result |
|---|---|
| Security | not checked (attack payloads turned off) |
| Data unchanged | FAIL: 0 of 287 comparable valid inputs give the same output |
| Needs review | 13 of 13 inputs in review categories (inputs that break your dbt tests (stg_google_ads__keyword_stats: not_null(date_day); stg_google_ads__keyword_stats: not_null(keyword_id); stg_google_ads__keyword_stats: unique_combination_of_columns(keyword_id, date_day))) differ |

**Why:** the fix changes output on 287 valid inputs.

**What could go wrong:**

- **Numbers change.** If `type` is 'a; "b"', in `google_ads__keyword_report`, `account_id` for '2021-01-12' changes from 2121450128 to empty (and 29 more cells).
  - case 000: `delimiter-mix` input 'a; "b"' in `ad_group_history_data.type` (changed)
  - google_ads__keyword_report: row 1, account_id: '2121450128' -> ''
  - google_ads__keyword_report: row 1, campaign_id: '344106493' -> ''
- **Numbers change.** If `campaign_name` is 'a; "b"', in `google_ads__keyword_report`, `account_id` for '2021-01-12' changes from 2121450128 to empty (and 29 more cells).
  - case 001: `delimiter-mix` input 'a; "b"' in `ad_group_history_data.campaign_name` (changed)
  - google_ads__keyword_report: row 1, account_id: '2121450128' -> ''
  - google_ads__keyword_report: row 1, campaign_id: '344106493' -> ''
- **Numbers change.** If `name` is 'a; "b"', in `google_ads__keyword_report`, `account_id` for '2021-01-12' changes from 2121450128 to empty (and 29 more cells).
  - case 002: `delimiter-mix` input 'a; "b"' in `ad_group_history_data.name` (changed)
  - google_ads__keyword_report: row 1, account_id: '2121450128' -> ''
  - google_ads__keyword_report: row 1, campaign_id: '344106493' -> ''
- **Numbers change.** If `status` is 'a; "b"', in `google_ads__keyword_report`, `account_id` for '2021-01-12' changes from 2121450128 to empty (and 29 more cells).
  - case 003: `delimiter-mix` input 'a; "b"' in `ad_group_history_data.status` (changed)
  - google_ads__keyword_report: row 1, account_id: '2121450128' -> ''
  - google_ads__keyword_report: row 1, campaign_id: '344106493' -> ''
- **Numbers change.** If `id` is the number 0, in `google_ads__keyword_report`, `account_id` for '2021-01-13' changes from 2121450128 to empty (and 2 more cells).
  - case 004: `numeric-format` input '0' in `ad_group_history_data.id` (changed); input shrunk to the rows that show it
  - google_ads__keyword_report: row 1, account_id: '2121450128' -> ''
  - google_ads__keyword_report: row 1, campaign_id: '344106493' -> ''
- **Numbers change.** If `id` has extra spaces (' 42 '), in `google_ads__keyword_report`, `account_id` for '2021-01-13' changes from 2121450128 to empty (and 2 more cells).
  - case 005: `whitespace` input ' 42 ' in `ad_group_history_data.id` (changed); input shrunk to the rows that show it
  - google_ads__keyword_report: row 1, account_id: '2121450128' -> ''
  - google_ads__keyword_report: row 1, campaign_id: '344106493' -> ''
- **Numbers change.** If an `ad_group_history_data` row has an empty `id`, in `google_ads__keyword_report`, `account_id` for '2021-01-12' changes from 2121450128 to empty (and 29 more cells).
  - case 006: `empty` input '' in `ad_group_history_data.id` (changed)
  - google_ads__keyword_report: row 1, account_id: '2121450128' -> ''
  - google_ads__keyword_report: row 1, campaign_id: '344106493' -> ''
- **Numbers change.** If `id` repeats the value of another row (23289504013), in `google_ads__keyword_report`, `account_id` for '2021-01-12' changes from 2121450128 to empty (and 29 more cells).
  - case 007: `duplicate` input '23289504013' in `ad_group_history_data.id` (changed)
  - google_ads__keyword_report: row 1, account_id: '2121450128' -> ''
  - google_ads__keyword_report: row 1, campaign_id: '344106493' -> ''

Proof ID `5e1cd5681547034b` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/google_ads@v0.9.1/out/integration_tests_dbt_project/proof.json`
