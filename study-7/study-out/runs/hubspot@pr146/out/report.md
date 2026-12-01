## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `hubspot__contact_lists`, columns `total_unsubscribes`, `total_unique_unsubscribes` disappear. |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 229 valid inputs.**

For example: If the file is tables as given, in `hubspot__contact_lists`, columns `total_unsubscribes`, `total_unique_unsubscribes` disappear.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/hubspot@pr146/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `86b93f6e0941` (original) vs working tree (fix); changed: `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/index.html` and 19 more. dbt project: changed `hubspot__contact_lists`, `hubspot__contacts`, `hubspot__email_campaigns`, `hubspot__email_sends`, `hubspot__marketing_campaigns_standardized`, `hubspot__marketing_contacts_standardized`, `hubspot__marketing_events_standardized`, `int_hubspot__email_metrics__by_contact_list`; compared `hubspot__contact_lists`, `hubspot__contacts`, `hubspot__email_campaigns`, `hubspot__email_sends`; SQL on warehouse; tables `engagement_data` (engagement_data.csv), `email_event_status_change_data` (email_event_status_change_data.csv), `engagement_contact_data` (engagement_contact_data.csv), `contact_data` (contact_data.csv), `contact_list_data_postgres` (contact_list_data_postgres.csv), `contact_list_member_data` (contact_list_member_data.csv), `email_campaign_data` (email_campaign_data.csv), `engagement_deal_data` (engagement_deal_data.csv), `engagement_company_data` (engagement_company_data.csv), `email_event_data` (email_event_data.csv), `email_event_sent_data_postgres` (email_event_sent_data_postgres.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 229 comparable valid inputs give the same output |
| Not comparable | 30 valid inputs made the original fail too |
| Needs review | 49 of 49 inputs in review categories () differ |

- Note: 30 valid inputs could not be compared because the original failed on them

**What could go wrong:**

- **Values change.** If the file is tables as given, in `hubspot__contact_lists`, columns `total_unsubscribes`, `total_unique_unsubscribes` disappear.
  - case 000: `file-structure` input '<tables as given>' (changed)
  - hubspot__contact_lists: header: [['is_contact_list_deleted', '_fivetran_synced', 'created_timestamp', 'is_deletable', 'is_dynamic', 'contact_list_id', 'metadata_error', 'metadata_last_processing_st...
  - hubspot__contacts: header: [['contact_id', 'is_contact_deleted', 'calculated_merged_vids', 'email', 'contact_company', 'first_name', 'last_name', 'created_date', 'job_title', 'company_annual_revenu...
  - the same change on 7 more input(s): case 001 (a; "b"), case 003 (0), case 005 (9007199254740993 / 1), case 006 (no detail), case 007 (Ünïcødé), ...

Proof ID `76057195ff079557` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/hubspot@pr146/out/integration_tests_dbt_project/proof.json`
