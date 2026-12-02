## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `google_ads__keyword_report`, `account_id` for '2021-01-12' changes from 2121450128 to empty (and 29 more cells). |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 95 valid inputs.**

For example: If the file is tables as given, in `google_ads__keyword_report`, `account_id` for '2021-01-12' changes from 2121450128 to empty (and 29 more cells).

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/google_ads@v0.9.1/out/integration_tests_dbt_project/proof.json`

Reason code: `SAMPLE_DIFFERS`

`integration_tests`: commit `bfea2ac56bd6` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/index.html`, `docs/manifest.json` and 3 more. dbt project: changed `google_ads__keyword_report`; compared `google_ads__keyword_report`; SQL on warehouse; tables `keyword_stats_data` (keyword_stats_data.csv), `ad_group_criterion_history_data` (ad_group_criterion_history_data.csv), `campaign_history_data` (campaign_history_data.csv), `ad_group_history_data` (ad_group_history_data.csv), `account_history_data` (account_history_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 190 of 285 comparable valid inputs give the same output |
| Needs review | 4 of 15 inputs in review categories (inputs that break your dbt tests (stg_google_ads__keyword_stats: not_null(date_day); stg_google_ads__keyword_stats: not_null(keyword_id); stg_google_ads__keyword_stats: unique_combination_of_columns(keyword_id, date_day))) differ |

**What could go wrong:**

- **Numbers change.** If the file is tables as given, in `google_ads__keyword_report`, `account_id` for '2021-01-12' changes from 2121450128 to empty (and 29 more cells).
  - case 000: `file-structure` input '<tables as given>' (changed)
  - google_ads__keyword_report: row 1, account_id: '2121450128' -> ''
  - google_ads__keyword_report: row 1, campaign_id: '344106493' -> ''
- **Numbers change.** If `customer_id` is the number 0, in `google_ads__keyword_report`, `account_id` for '2021-03-19' changes from 0 to empty (and 2 more cells).
  - case 004: `numeric-format` input '0' in `keyword_stats_data.customer_id` (changed); input shrunk to the rows that show it
  - google_ads__keyword_report: row 3, account_id: '0' -> '2121450128'
- **Numbers change.** If `customer_id` has extra spaces (' 42 '), in `google_ads__keyword_report`, `account_id` for '2021-03-19' changes from 42 to empty (and 2 more cells).
  - case 005: `whitespace` input ' 42 ' in `keyword_stats_data.customer_id` (changed); input shrunk to the rows that show it
  - google_ads__keyword_report: row 3, account_id: '42' -> '2121450128'
- **Numbers change.** If a `keyword_stats_data` row has an empty `customer_id`, in `google_ads__keyword_report`, `campaign_id` for '2021-03-19' changes from 9935249409 to empty (and 1 more cell).
  - case 006: `empty` input '' in `keyword_stats_data.customer_id` (changed); input shrunk to the rows that show it
  - google_ads__keyword_report: row 3, account_id: '' -> '2121450128'
- **Numbers change.** If `ad_group_criterion_criterion_id` is the number 0, in `google_ads__keyword_report`, `account_id` for '2021-03-19' changes from 2121450128 to empty (and 2 more cells).
  - case 034: `numeric-format` input '0' in `keyword_stats_data.ad_group_criterion_criterion_id` (changed); input shrunk to the rows that show it
  - google_ads__keyword_report: row 3, account_id: '2121450128' -> ''
  - google_ads__keyword_report: row 3, campaign_name: 'Zj9yTjsXtiWREoWWkz3kww==' -> ''
- **Numbers change.** If `ad_group_criterion_criterion_id` has extra spaces (' 42 '), in `google_ads__keyword_report`, `account_id` for '2021-03-19' changes from 2121450128 to empty (and 4 more cells).
  - case 035: `whitespace` input ' 42 ' in `keyword_stats_data.ad_group_criterion_criterion_id` (changed)
  - google_ads__keyword_report: row 3, account_id: '2121450128' -> ''
  - google_ads__keyword_report: row 3, campaign_name: 'Zj9yTjsXtiWREoWWkz3kww==' -> ''
  - the same change on 1 more input(s): case 036 (no detail)
- **Values change.** If `ad_group_id` is the number 0, in `google_ads__keyword_report`, `ad_group_name` for '2021-03-19' changes from empty to 'G+b561Y/O/hceLQhm/Cd6Q==' (and 1 more cell).
  - case 039: `numeric-format` input '0' in `keyword_stats_data.ad_group_id` (changed)
  - google_ads__keyword_report: row 3, ad_group_name: '' -> 'G+b561Y/O/hceLQhm/Cd6Q=='
  - google_ads__keyword_report: row 3, ad_group_id: '0' -> '23289504013'

Proof ID `b7cfdb21fb4f7e5c` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/google_ads@v0.9.1/out/integration_tests_dbt_project/proof.json`
