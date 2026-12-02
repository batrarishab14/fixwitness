## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `google_ads__keyword_report`, `account_id` for '2021-01-12' changes from 2121450128 to empty (and 29 more cells). |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 92 valid inputs.**

For example: If the file is tables as given, in `google_ads__keyword_report`, `account_id` for '2021-01-12' changes from 2121450128 to empty (and 29 more cells).

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/google_ads@v0.9.1/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `bfea2ac56bd6` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/index.html`, `docs/manifest.json` and 3 more. dbt project: changed `google_ads__keyword_report`; compared `google_ads__keyword_report`; SQL on warehouse; tables `ad_group_history_data` (ad_group_history_data.csv), `account_history_data` (account_history_data.csv), `keyword_stats_data` (keyword_stats_data.csv), `ad_group_criterion_history_data` (ad_group_criterion_history_data.csv), `campaign_history_data` (campaign_history_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 196 of 288 comparable valid inputs give the same output |
| Needs review | 4 of 12 inputs in review categories (inputs that break your dbt tests (stg_google_ads__keyword_stats: not_null(date_day); stg_google_ads__keyword_stats: not_null(keyword_id); stg_google_ads__keyword_stats: unique_combination_of_columns(keyword_id, date_day))) differ |

**What could go wrong:**

- **Numbers change.** If the file is tables as given, in `google_ads__keyword_report`, `account_id` for '2021-01-12' changes from 2121450128 to empty (and 29 more cells).
  - case 000: `file-structure` input '<tables as given>' (changed)
  - google_ads__keyword_report: row 1, account_id: '2121450128' -> ''
  - google_ads__keyword_report: row 1, campaign_id: '344106493' -> ''
- **Numbers change.** If every `id` in `ad_group_history_data` is empty (NULL), in `google_ads__keyword_report`, `account_id` for '2021-03-15' changes from 2121450128 to empty (and 2 more cells).
  - case 056: `null-column` input '<all NULL>' in `ad_group_history_data.id` (changed); input shrunk to the rows that show it
  - google_ads__keyword_report: row 1, account_id: '2121450128' -> ''
  - google_ads__keyword_report: row 1, campaign_name: 'Zj9yTjsXtiWREoWWkz3kww==' -> ''
- **Numbers change.** If every `campaign_id` in `ad_group_history_data` is empty (NULL), in `google_ads__keyword_report`, `account_id` for '2021-03-15' changes from 2121450128 to empty (and 3 more cells).
  - case 059: `null-column` input '<all NULL>' in `ad_group_history_data.campaign_id` (changed); input shrunk to the rows that show it
  - google_ads__keyword_report: row 1, account_id: '2121450128' -> ''
  - google_ads__keyword_report: row 1, campaign_name: 'Zj9yTjsXtiWREoWWkz3kww==' -> ''
- **Numbers change.** If `id` is the number 0, in `google_ads__keyword_report`, `account_id` for '2021-01-13' changes from 2121450128 to empty (and 2 more cells).
  - case 071: `numeric-format` input '0' in `account_history_data.id` (changed); input shrunk to the rows that show it
  - google_ads__keyword_report: row 1, account_id: '2121450128' -> ''
  - google_ads__keyword_report: row 2, account_id: '2121450128' -> ''
  - the same change on 2 more input(s): case 072 (42), case 073 (no detail)
- **Numbers change.** If two `account_history_data` rows of the same group have `id` = 9007199254740993 and 1, in `google_ads__keyword_report`, `account_id` for '2021-01-12' changes from 2121450128 to empty (and 14 more cells).
  - case 074: `pairs` input '9007199254740993 | 1' in `account_history_data.id` (changed)
  - google_ads__keyword_report: row 1, account_id: '2121450128' -> ''
  - google_ads__keyword_report: row 2, account_id: '2121450128' -> ''
  - the same change on 1 more input(s): case 100 (all NULL)

Proof ID `f94cddc2b963bc85` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/google_ads@v0.9.1/out/integration_tests_dbt_project/proof.json`
