## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | On the sample as given, in `fivetran_log__schema_changelog`, column `unique_schema_change_key` appears. |

---

### `integration_tests (dbt project)`


**The fix changes output on 286 valid inputs.**

For example: On the sample as given, in `fivetran_log__schema_changelog`, column `unique_schema_change_key` appears.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/fivetran_log@pr35/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `0b06213c573a` (original) vs working tree (fix); changed: `integration_tests/dbt_project.yml`, `models/fivetran_log__schema_changelog.sql`. dbt project: changed `fivetran_log__schema_changelog`; compared `fivetran_log__schema_changelog`; SQL on warehouse; tables `connector` (connector.csv), `destination` (destination.csv), `log` (log.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 286 comparable valid inputs give the same output |
| Needs review | 16 of 16 inputs in review categories () differ |

**What could go wrong:**

- **Values change.** On the sample as given, in `fivetran_log__schema_changelog`, column `unique_schema_change_key` appears.
  - case 000: `file-structure` input '<sample as given>' in `connector` (changed)
  - fivetran_log__schema_changelog: header: [['connector_id', 'connector_name', 'destination_id', 'destination_name', 'created_at', 'event_subtype', 'message_data', 'table_name', 'schema_name']] -> [['...
  - the same change on 7 more input(s): case 001 (extra column at the end), case 002 (a; "b"), case 003 (a; "b"), case 004 (a; "b"), case 005 (a; "b"), ...

Proof ID `7dc3e12bd234a048` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/fivetran_log@pr35/out/integration_tests_dbt_project/proof.json`
