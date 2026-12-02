## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If two `linkedin_creative_history_data` rows of the same group have `click_uri` = 'https://google.com' and 'HTTPS://GOOGLE.COM', in `linkedin_ads__url_report`, the output has 2 rows instead of 1; a new row for '2020-10-17T00:00:00' appears. |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 1 valid inputs.**

For example: If two `linkedin_creative_history_data` rows of the same group have `click_uri` = 'https://google.com' and 'HTTPS://GOOGLE.COM', in `linkedin_ads__url_report`, the output has 2 rows instead of 1; a new row for '2020-10-17T00:00:00' appears.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/linkedin@v0.6.1/out/integration_tests_dbt_project/proof.json`

Reason code: `INPUT_DIFFERS`

`integration_tests`: commit `8a5471a75f64` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json`, `docs/run_results.json` and 2 more. dbt project: changed `linkedin_ads__url_report`; compared `linkedin_ads__url_report`; SQL on warehouse; tables `linkedin_ad_analytics_by_creative_data` (linkedin_ad_analytics_by_creative_data.csv), `linkedin_campaign_history_data` (linkedin_campaign_history_data.csv), `linkedin_campaign_group_history_data` (linkedin_campaign_group_history_data.csv), `linkedin_account_history_data` (linkedin_account_history_data.csv), `linkedin_creative_history_data` (linkedin_creative_history_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 297 of 298 comparable valid inputs give the same output |
| Needs review | 0 of 2 inputs in review categories (inputs that break your dbt tests (stg_linkedin_ads__ad_analytics_by_creative: not_null(creative_id))) differ |

**What could go wrong:**

- **Rows added or lost.** If two `linkedin_creative_history_data` rows of the same group have `click_uri` = 'https://google.com' and 'HTTPS://GOOGLE.COM', in `linkedin_ads__url_report`, the output has 2 rows instead of 1; a new row for '2020-10-17T00:00:00' appears.
  - case 288: `pairs` input 'https://google.com | HTTPS://GOOGLE.COM' in `linkedin_creative_history_data.click_uri` (changed); input shrunk to the rows that show it
  - linkedin_ads__url_report: row count: 1 -> 2
  - linkedin_ads__url_report: row 1, click_uri: 'https://google.com' -> 'HTTPS://GOOGLE.COM'

Proof ID `55d918e158e99896` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/linkedin@v0.6.1/out/integration_tests_dbt_project/proof.json`
