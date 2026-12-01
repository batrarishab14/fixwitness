## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If `associated_contact_id` is 2147483648, the fix fails (fixwitness.sqlrun: query failed: NumericValueOutOfRange: value "2147483648" is out of range for type integer) while the original runs. |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 2 valid inputs.**

For example: If `associated_contact_id` is 2147483648, the fix fails (fixwitness.sqlrun: query failed: NumericValueOutOfRange: value "2147483648" is out of range for type integer) while the original runs.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/hubspot@v1.9.3/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `8c0917161404` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json`, `integration_tests/dbt_project.yml` and 3 more. dbt project: changed `hubspot__marketing_event_performance`, `stg_hubspot__conversation_thread`; compared `hubspot__conversations`, `hubspot__marketing_event_performance`; SQL on warehouse; tables `conversation_actor_data` (conversation_actor_data.csv), `conversation_message_history_data` (conversation_message_history_data.csv), `conversation_thread_data` (conversation_thread_data.csv), `marketing_event_data` (marketing_event_data.csv), `conversation_channel_data` (conversation_channel_data.csv), `marketing_event_list_data` (marketing_event_list_data.csv), `conversation_channel_account_data` (conversation_channel_account_data.csv), `contact_data` (contact_data.csv), `conversation_message_recipient_data` (conversation_message_recipient_data.csv), `conversation_inbox_data` (conversation_inbox_data.csv), `marketing_event_participant_data` (marketing_event_participant_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 294 of 296 comparable valid inputs give the same output |
| Not comparable | 6 valid inputs made the original fail too |
| Needs review | 0 of 6 inputs in review categories () differ |

- Note: 6 valid inputs could not be compared because the original failed on them

**What could go wrong:**

- **The job fails.** If `associated_contact_id` is 2147483648, the fix fails (fixwitness.sqlrun: query failed: NumericValueOutOfRange: value "2147483648" is out of range for type integer) while the original runs.
  - case 298: `int-overflow` input '2147483648' in `conversation_thread_data.associated_contact_id` (after-failed); input shrunk to the rows that show it
  - the fix failed where the original worked: fixwitness.sqlrun: query failed: NumericValueOutOfRange: value "2147483648" is out of range for type integer
  - the same change on 1 more input(s): case 299 (2147483648)

Proof ID `f5e23347c7b4bcea` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/hubspot@v1.9.3/out/integration_tests_dbt_project/proof.json`
