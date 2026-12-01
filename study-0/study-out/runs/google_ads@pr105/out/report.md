## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If `ad_group_id` is the number 0, in `google_ads__keyword_report`, `type` for 'test.fw_compiled' changes from 'KEYWORD' to empty (and 3 more cells). |

---

### `integration_tests (dbt project)`


**The fix changes output on 4 valid inputs.**

For example: If `ad_group_id` is the number 0, in `google_ads__keyword_report`, `type` for 'test.fw_compiled' changes from 'KEYWORD' to empty (and 3 more cells).

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/google_ads@pr105/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `310fd134db03` (original) vs working tree (fix); changed: `models/google_ads__keyword_report.sql`, `models/staging/stg_google_ads__ad_group_criterion_history.sql`, `models/staging/stg_google_ads__campaign_criterion_history.sql`. dbt project: changed `google_ads__keyword_report`, `stg_google_ads__ad_group_criterion_history`, `stg_google_ads__campaign_criterion_history`; compared `google_ads__campaign_bid_modifiers_report`, `google_ads__campaign_budget_diagnostics_report`, `google_ads__keyword_report`; SQL on warehouse; tables `campaign_budget_history_data` (campaign_budget_history_data.csv), `account_history_data` (account_history_data.csv), `ad_group_criterion_history_data` (ad_group_criterion_history_data.csv), `campaign_stats_data` (campaign_stats_data.csv), `keyword_stats_data` (keyword_stats_data.csv), `ad_group_history_data` (ad_group_history_data.csv), `campaign_bid_modifier_history_data` (campaign_bid_modifier_history_data.csv), `campaign_criterion_history_data` (campaign_criterion_history_data.csv), `campaign_history_data` (campaign_history_data.csv), `campaign_bidding_strategy_history_data` (campaign_bidding_strategy_history_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 300 of 304 comparable valid inputs give the same output |
| Needs review | 0 of 4 inputs in review categories () differ |

**What could go wrong:**

- **Values change.** If `ad_group_id` is the number 0, in `google_ads__keyword_report`, `type` for 'test.fw_compiled' changes from 'KEYWORD' to empty (and 3 more cells).
  - case 097: `numeric-format` input '0' in `keyword_stats_data.ad_group_id` (changed); input shrunk to the rows that show it
  - google_ads__keyword_report: row 3, type: 'KEYWORD' -> ''
  - google_ads__keyword_report: row 3, status: 'ENABLED' -> ''
  - the same change on 1 more input(s): case 098 (no detail)
- **Values change.** If two `keyword_stats_data` rows of the same group have `ad_group_id` = 9007199254740993 and 1, in `google_ads__keyword_report`, `type` changes from 'KEYWORD' to empty (and 7 more cells).
  - case 100: `pairs` input '9007199254740993 | 1' in `keyword_stats_data.ad_group_id` (changed); input shrunk to the rows that show it
  - google_ads__keyword_report: row 3, type: 'KEYWORD' -> ''
  - google_ads__keyword_report: row 3, status: 'ENABLED' -> ''
- **Values change.** If every `ad_group_id` in `keyword_stats_data` is empty (NULL), in `google_ads__keyword_report`, `type` changes from 'KEYWORD' to empty (and 11 more cells).
  - case 124: `null-column` input '<all NULL>' in `keyword_stats_data.ad_group_id` (changed)
  - google_ads__keyword_report: row 1, type: 'KEYWORD' -> ''
  - google_ads__keyword_report: row 1, status: 'ENABLED' -> ''

Proof ID `b865b532f750a525` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/google_ads@pr105/out/integration_tests_dbt_project/proof.json`
