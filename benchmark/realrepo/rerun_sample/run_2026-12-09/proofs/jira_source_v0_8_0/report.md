## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | On the sample as given, in `stg_jira__issue_field_history`, column `is_active` appears. |

Not checked: `.buildkite/scripts/run_models.sh` (CI configuration); `.gitignore` (not code); `CHANGELOG.md` (documentation); `LICENSE` (not code); `README.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (deleted: nothing to run); `integration_tests/.gitignore` (not code); `integration_tests/requirements.txt` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 274 valid inputs.**

For example: On the sample as given, in `stg_jira__issue_field_history`, column `is_active` appears.

Reproduce it: `fixwitness replay /tmp/rr/out/run1/runs/jira_source_v0_8_0/out/integration_tests_dbt_project/proof.json`

Reason code: `SAMPLE_DIFFERS`

`integration_tests`: commit `242db692363f` (original) vs working tree (fix); changed: `.buildkite/scripts/run_models.sh`, `.gitignore`, `CHANGELOG.md`, `LICENSE`, `README.md` and 17 more. dbt project: changed `stg_jira__issue_field_history`, `stg_jira__issue_multiselect_history`, `stg_jira__user`; compared `stg_jira__issue_field_history`, `stg_jira__issue_multiselect_history`, `stg_jira__user`; SQL on warehouse; tables `issue_multiselect_history` (issue_multiselect_history.csv), `user` (user.csv), `issue_field_history` (issue_field_history.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 274 comparable valid inputs give the same output |
| Needs review | 26 of 26 inputs in review categories (inputs that break your dbt tests (stg_jira__issue_field_history: unique_combination_of_columns(field_id, issue_id, updated_at); stg_jira__issue_multiselect_history: unique_combination_of_columns(_fivetran_id, updated_at); stg_jira__user: not_null(user_id); stg_jira__user: unique(user_id))) differ |

**Schema and config changes (read from the manifests, no data):**

- [medium] `stg_jira__issue_field_history`: column added - output column is_active added
- [medium] `stg_jira__issue_multiselect_history`: column added - output column is_active added
- [medium] `stg_jira__user`: column added - output column is_active added

_Not checked: dbt tests, documentation, exposures, grants and hooks; how the warehouse treats a new materialization or type (only the declared change is reported); who queries the changed relations outside dbt (dashboards, other tools)._

**What could go wrong:**

- **Values change.** On the sample as given, in `stg_jira__issue_field_history`, column `is_active` appears.
  - case 000: `file-structure` input '<sample as given>' in `issue_multiselect_history` (changed)
  - stg_jira__issue_field_history: header: [['field_id', 'issue_id', 'updated_at', 'field_value', '_fivetran_synced']] -> [['field_id', 'issue_id', 'updated_at', 'field_value', 'is_active', '_fivetran_...
  - stg_jira__issue_multiselect_history: header: [['_fivetran_id', 'field_id', 'issue_id', 'updated_at', 'field_value', '_fivetran_synced']] -> [['_fivetran_id', 'field_id', 'issue_id', 'updated_at', '...
  - the same change on 7 more input(s): case 001 (extra column at the end), case 002 (a; "b"), case 003 (a; "b"), case 004 (a; "b" (in an added 'note' column)), case 005 ("a"; b), ...

Proof ID `39b6db376a446318` · re-check with `fixwitness replay /tmp/rr/out/run1/runs/jira_source_v0_8_0/out/integration_tests_dbt_project/proof.json`
