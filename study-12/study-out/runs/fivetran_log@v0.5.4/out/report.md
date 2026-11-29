## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is sample as given, in `fivetran_log__connector_status`, `last_sync_completed_at` for 'intrinsic_departed' changes from empty to '2021-12-09T14:27:00.504000'. |

Not checked: `CHANGELOG.md` (documentation)

---

### `integration_tests (dbt project)`


`integration_tests`: commit `4690ad5af12c` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `integration_tests/ci/sample.profiles.yml`, `integration_tests/dbt_project.yml`, `models/fivetran_log.yml` and 1 more. dbt project: changed `fivetran_log__connector_status`; compared `fivetran_log__audit_table`, `fivetran_log__connector_daily_events`, `fivetran_log__connector_status`, `fivetran_log__schema_changelog`; SQL on warehouse; tables `connector` (connector.csv), `destination` (destination.csv), `log` (log.csv)

| Check | Result |
|---|---|
| Security | not checked (attack payloads turned off) |
| Data unchanged | FAIL: 169 of 583 comparable valid inputs give the same output |
| Needs review | 16 of 19 inputs in review categories () differ |

**Why:** the fix changes output on 414 valid inputs.

**What could go wrong:**

- **Values change.** If the file is sample as given, in `fivetran_log__connector_status`, `last_sync_completed_at` for 'intrinsic_departed' changes from empty to '2021-12-09T14:27:00.504000'.
  - case 001: `file-structure` input '<sample as given>' in `connector` (changed)
  - fivetran_log__connector_status: row 2, last_sync_completed_at: '' -> '2021-12-09T14:27:00.504000'
- **Values change.** If the input has another column layout (<extra column at the end>), in `fivetran_log__connector_status`, `last_sync_completed_at` for 'intrinsic_departed' changes from empty to '2021-12-09T14:27:00.504000'.
  - case 002: `schema` input '<extra column at the end>' in `connector` (changed); input shrunk to the rows that show it
  - fivetran_log__connector_status: row 2, last_sync_completed_at: '' -> '2021-12-09T14:27:00.504000'
- **Values change.** If `connecting_user_id` is 'a; "b"', in `fivetran_log__connector_status`, `last_sync_completed_at` for 'intrinsic_departed' changes from empty to '2021-12-09T14:27:00.504000'.
  - case 004: `delimiter-mix` input 'a; "b"' in `connector.connecting_user_id` (changed)
  - fivetran_log__connector_status: row 2, last_sync_completed_at: '' -> '2021-12-09T14:27:00.504000'
- **Values change.** If `connector_name` is 'a; "b"', in `fivetran_log__connector_status`, `last_sync_completed_at` for 'intrinsic_departed' changes from empty to '2021-12-09T14:27:00.504000'.
  - case 005: `delimiter-mix` input 'a; "b"' in `connector.connector_name` (changed)
  - fivetran_log__connector_status: row 2, last_sync_completed_at: '' -> '2021-12-09T14:27:00.504000'
- **Values change.** If `connector_type` is 'a; "b"', in `fivetran_log__connector_status`, `last_sync_completed_at` for 'intrinsic_departed' changes from empty to '2021-12-09T14:27:00.504000'.
  - case 006: `delimiter-mix` input 'a; "b"' in `connector.connector_type` (changed)
  - fivetran_log__connector_status: row 2, last_sync_completed_at: '' -> '2021-12-09T14:27:00.504000'
- **Values change.** If a value is 'a; "b" (in an added 'note' column)', in `fivetran_log__connector_status`, `last_sync_completed_at` for 'intrinsic_departed' changes from empty to '2021-12-09T14:27:00.504000'.
  - case 008: `delimiter-mix` input 'a; "b" (in an added \'note\' column)' in `connector` (changed)
  - fivetran_log__connector_status: row 2, last_sync_completed_at: '' -> '2021-12-09T14:27:00.504000'
- **Values change.** If `connector_name` is '"a"; b', in `fivetran_log__connector_status`, `last_sync_completed_at` for 'intrinsic_departed' changes from empty to '2021-12-09T14:27:00.504000'.
  - case 010: `delimiter-mix` input '"a"; b' in `connector.connector_name` (changed)
  - fivetran_log__connector_status: row 2, last_sync_completed_at: '' -> '2021-12-09T14:27:00.504000'
- **Values change.** If `connector_type` is '"a"; b', in `fivetran_log__connector_status`, `last_sync_completed_at` for 'intrinsic_departed' changes from empty to '2021-12-09T14:27:00.504000'.
  - case 011: `delimiter-mix` input '"a"; b' in `connector.connector_type` (changed)
  - fivetran_log__connector_status: row 2, last_sync_completed_at: '' -> '2021-12-09T14:27:00.504000'

Proof ID `ff4c4d48a5550b28` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/fivetran_log@v0.5.4/out/integration_tests_dbt_project/proof.json`
