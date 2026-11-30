## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | On the sample as given, in `fivetran_log__connector_status`, `last_sync_completed_at` for 'intrinsic_departed' changes from empty to '2021-12-09T14:27:00.504000'. |

Not checked: `CHANGELOG.md` (documentation)

---

### `integration_tests (dbt project)`


**The fix changes output on 242 valid inputs.**

For example: On the sample as given, in `fivetran_log__connector_status`, `last_sync_completed_at` for 'intrinsic_departed' changes from empty to '2021-12-09T14:27:00.504000'.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/fivetran_log@v0.5.4/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `4690ad5af12c` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `integration_tests/ci/sample.profiles.yml`, `integration_tests/dbt_project.yml`, `models/fivetran_log.yml` and 1 more. dbt project: changed `fivetran_log__connector_status`; compared `fivetran_log__audit_table`, `fivetran_log__connector_daily_events`, `fivetran_log__connector_status`, `fivetran_log__schema_changelog`; SQL on warehouse; tables `log` (log.csv), `connector` (connector.csv), `destination` (destination.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 43 of 285 comparable valid inputs give the same output |
| Needs review | 14 of 17 inputs in review categories () differ |

**What could go wrong:**

- **Values change.** On the sample as given, in `fivetran_log__connector_status`, `last_sync_completed_at` for 'intrinsic_departed' changes from empty to '2021-12-09T14:27:00.504000'.
  - case 001: `file-structure` input '<sample as given>' in `log` (changed)
  - fivetran_log__connector_status: row 2, last_sync_completed_at: '' -> '2021-12-09T14:27:00.504000'
  - the same change on 7 more input(s): case 002 (extra column at the end), case 003 (a; "b"), case 004 (a; "b"), case 005 (a; "b"), case 006 (a; "b"), ...

Proof ID `674dceae33e3da0b` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/fivetran_log@v0.5.4/out/integration_tests_dbt_project/proof.json`
