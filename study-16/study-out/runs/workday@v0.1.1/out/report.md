## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If a `workday_worker_position_history_data` row has an empty `_fivetran_start`, in `workday__employee_overview`, `position_id` for '7687e33f1595019b167eba8cd456b424' changes from empty to 'b6704e966cc4013c8be899b8a553f6bb' (and 11 more cells). |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 15 valid inputs.**

For example: If a `workday_worker_position_history_data` row has an empty `_fivetran_start`, in `workday__employee_overview`, `position_id` for '7687e33f1595019b167eba8cd456b424' changes from empty to 'b6704e966cc4013c8be899b8a553f6bb' (and 11 more cells).

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/workday@v0.1.1/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `7f0441e1ac8e` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/index.html`, `docs/manifest.json` and 8 more. dbt project: changed `stg_workday__personal_information`, `stg_workday__worker`, `stg_workday__worker_position`, `stg_workday__worker_position_organization`, `workday__employee_overview`; compared `workday__employee_overview`, `workday__organization_overview`; SQL on warehouse; tables `workday_organization_role_data` (workday_organization_role_data.csv), `workday_military_service_data` (workday_military_service_data.csv), `workday_worker_position_history_data` (workday_worker_position_history_data.csv), `workday_person_contact_email_address_data` (workday_person_contact_email_address_data.csv), `workday_worker_history_data` (workday_worker_history_data.csv), `workday_person_name_data` (workday_person_name_data.csv), `workday_personal_information_history_data` (workday_personal_information_history_data.csv), `workday_worker_position_organization_history_data` (workday_worker_position_organization_history_data.csv), `workday_personal_information_ethnicity_data` (workday_personal_information_ethnicity_data.csv), `workday_organization_data` (workday_organization_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 285 of 300 comparable valid inputs give the same output |

**What could go wrong:**

- **Values change.** If a `workday_worker_position_history_data` row has an empty `_fivetran_start`, in `workday__employee_overview`, `position_id` for '7687e33f1595019b167eba8cd456b424' changes from empty to 'b6704e966cc4013c8be899b8a553f6bb' (and 11 more cells).
  - case 027: `empty` input '' in `workday_worker_position_history_data._fivetran_start` (changed); input shrunk to the rows that show it
  - workday__employee_overview: row 3, position_id: '' -> 'b6704e966cc4013c8be899b8a553f6bb'
  - workday__employee_overview: row 3, business_title: '' -> 'true'
- **Values change.** If a `workday_worker_position_history_data` row has an empty `_fivetran_end`, in `workday__employee_overview`, `position_id` for '7687e33f1595019b167eba8cd456b424' changes from empty to 'b6704e966cc4013c8be899b8a553f6bb' (and 11 more cells).
  - case 030: `empty` input '' in `workday_worker_position_history_data._fivetran_end` (changed); input shrunk to the rows that show it
  - workday__employee_overview: row 3, position_id: '' -> 'b6704e966cc4013c8be899b8a553f6bb'
  - workday__employee_overview: row 3, business_title: '' -> 'true'
- **Values change.** If every `_fivetran_start` in `workday_worker_position_history_data` is empty (NULL), in `workday__employee_overview`, `position_id` for '7687e33f1595019b167eba8cd456b424' changes from empty to 'b6704e966cc4013c8be899b8a553f6bb' (and 11 more cells).
  - case 147: `null-column` input '<all NULL>' in `workday_worker_position_history_data._fivetran_start` (changed); input shrunk to the rows that show it
  - workday__employee_overview: row 2, position_id: '' -> 'd0e0ae2f7be848cb8f19178750a21564'
  - workday__employee_overview: row 2, business_title: '' -> 'true'
- **Values change.** If every `_fivetran_end` in `workday_worker_position_history_data` is empty (NULL), in `workday__employee_overview`, `position_id` for '7687e33f1595019b167eba8cd456b424' changes from empty to 'b6704e966cc4013c8be899b8a553f6bb' (and 11 more cells).
  - case 148: `null-column` input '<all NULL>' in `workday_worker_position_history_data._fivetran_end` (changed); input shrunk to the rows that show it
  - workday__employee_overview: row 2, position_id: '' -> 'd0e0ae2f7be848cb8f19178750a21564'
  - workday__employee_overview: row 2, business_title: '' -> 'true'
- **Values change.** If a `workday_worker_position_history_data` row has `_fivetran_active` set to 'false', in `workday__employee_overview`, `position_id` for '7687e33f1595019b167eba8cd456b424' changes from 'b6704e966cc4013c8be899b8a553f6bb' to empty (and 11 more cells).
  - case 189: `flip` input 'false' in `workday_worker_position_history_data._fivetran_active` (changed); input shrunk to the rows that show it
  - workday__employee_overview: row 3, position_id: 'b6704e966cc4013c8be899b8a553f6bb' -> ''
  - workday__employee_overview: row 3, business_title: 'true' -> ''
- **Rows added or lost.** If a `workday_worker_history_data` row has an empty `_fivetran_start`, in `workday__employee_overview`, the output has 1 row instead of 0; a new row for '7687e33f1595019b167eba8cd456b424' appears.
  - case 210: `empty` input '' in `workday_worker_history_data._fivetran_start` (changed); input shrunk to the rows that show it
  - workday__employee_overview: row count: 2 -> 3
  - workday__employee_overview: row 2, worker_id: '7687e33f159501c831d2f28cd4560225' -> '7687e33f1595019b167eba8cd456b424'
- **Rows added or lost.** If a `workday_worker_history_data` row has an empty `_fivetran_end`, in `workday__employee_overview`, the output has 3 rows instead of 2; a new row for '7687e33f1595019b167eba8cd456b424' appears.
  - case 213: `empty` input '' in `workday_worker_history_data._fivetran_end` (changed)
  - workday__employee_overview: row count: 2 -> 3
  - workday__employee_overview: row 2, worker_id: '7687e33f159501c831d2f28cd4560225' -> '7687e33f1595019b167eba8cd456b424'
- **Rows added or lost.** If every `_fivetran_start` in `workday_worker_history_data` is empty (NULL), in `workday__employee_overview`, the output has 3 rows instead of 0; a new row for '7687e33f1595017a1330268bd456a822' appears.
  - case 246: `null-column` input '<all NULL>' in `workday_worker_history_data._fivetran_start` (changed)
  - workday__employee_overview: row count: 0 -> 3

Proof ID `78ea9727e0fa80ac` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/workday@v0.1.1/out/integration_tests_dbt_project/proof.json`
