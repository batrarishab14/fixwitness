## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If a `workday_worker_position_organization_history_data` row has an empty `_fivetran_start`, in `workday__organization_overview`, `worker_id` for '9378b36dabd94cc391ef5392166aa00e' changes from empty to '7687e33f1595017a1330268bd456a822' (and 1 more cell). |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 15 valid inputs.**

For example: If a `workday_worker_position_organization_history_data` row has an empty `_fivetran_start`, in `workday__organization_overview`, `worker_id` for '9378b36dabd94cc391ef5392166aa00e' changes from empty to '7687e33f1595017a1330268bd456a822' (and 1 more cell).

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/workday@v0.1.1/out/integration_tests_dbt_project/proof.json`

Reason code: `INPUT_DIFFERS`

`integration_tests`: commit `7f0441e1ac8e` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/index.html`, `docs/manifest.json` and 8 more. dbt project: changed `stg_workday__personal_information`, `stg_workday__worker`, `stg_workday__worker_position`, `stg_workday__worker_position_organization`, `workday__employee_overview`; compared `workday__employee_overview`, `workday__organization_overview`; SQL on warehouse; tables `workday_person_name_data` (workday_person_name_data.csv), `workday_organization_data` (workday_organization_data.csv), `workday_personal_information_history_data` (workday_personal_information_history_data.csv), `workday_organization_role_data` (workday_organization_role_data.csv), `workday_worker_position_organization_history_data` (workday_worker_position_organization_history_data.csv), `workday_military_service_data` (workday_military_service_data.csv), `workday_worker_position_history_data` (workday_worker_position_history_data.csv), `workday_worker_history_data` (workday_worker_history_data.csv), `workday_personal_information_ethnicity_data` (workday_personal_information_ethnicity_data.csv), `workday_person_contact_email_address_data` (workday_person_contact_email_address_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 285 of 300 comparable valid inputs give the same output |

**What could go wrong:**

- **Values change.** If a `workday_worker_position_organization_history_data` row has an empty `_fivetran_start`, in `workday__organization_overview`, `worker_id` for '9378b36dabd94cc391ef5392166aa00e' changes from empty to '7687e33f1595017a1330268bd456a822' (and 1 more cell).
  - case 158: `empty` input '' in `workday_worker_position_organization_history_data._fivetran_start` (changed); input shrunk to the rows that show it
  - workday__organization_overview: row count: 5 -> 6
  - workday__organization_overview: row 4, organization_id: '98aba7979690012a84c95af32b057201' -> '9378b36dabd94cc391ef5392166aa00e'
  - the same change on 1 more input(s): case 173 (no detail)
- **Values change.** If every `_fivetran_start` in `workday_worker_position_organization_history_data` is empty (NULL), in `workday__organization_overview`, `worker_id` for '89e47473254c018ca67096f0d0447c00' changes from empty to '7687e33f1595017a1330268bd456a822' (and 1 more cell).
  - case 187: `null-column` input '<all NULL>' in `workday_worker_position_organization_history_data._fivetran_start` (changed); input shrunk to the rows that show it
  - workday__organization_overview: row count: 5 -> 6
  - workday__organization_overview: row 2, worker_id: '' -> '7687e33f1595017a1330268bd456a822'
- **Rows added or lost.** If every `_fivetran_end` in `workday_worker_position_organization_history_data` is empty (NULL), in `workday__organization_overview`, the output has 6 rows instead of 5; a new row for 'f62f2721e8194dfc9c6feb74cd8eb271' appears.
  - case 192: `null-column` input '<all NULL>' in `workday_worker_position_organization_history_data._fivetran_end` (changed); input shrunk to the rows that show it
  - workday__organization_overview: row count: 5 -> 6
  - workday__organization_overview: row 2, worker_id: '' -> '7687e33f1595017a1330268bd456a822'
- **Rows added or lost.** If a `workday_worker_position_organization_history_data` row has `_fivetran_active` set to 'false', in `workday__organization_overview`, the output has 5 rows instead of 6; the row for 'f62f2721e8194dfc9c6feb74cd8eb271' is missing.
  - case 197: `flip` input 'false' in `workday_worker_position_organization_history_data._fivetran_active` (changed)
  - workday__organization_overview: row count: 6 -> 5
  - workday__organization_overview: row 4, organization_id: '9378b36dabd94cc391ef5392166aa00e' -> '98aba7979690012a84c95af32b057201'
- **Values change.** If a `workday_worker_position_history_data` row has an empty `_fivetran_start`, in `workday__employee_overview`, `position_id` for '7687e33f1595019b167eba8cd456b424' changes from empty to 'b6704e966cc4013c8be899b8a553f6bb' (and 11 more cells).
  - case 211: `empty` input '' in `workday_worker_position_history_data._fivetran_start` (changed)
  - workday__employee_overview: row 3, position_id: '' -> 'b6704e966cc4013c8be899b8a553f6bb'
  - workday__employee_overview: row 3, business_title: '' -> 'true'
  - the same change on 1 more input(s): case 214 (no detail)
- **Values change.** If every `_fivetran_start` in `workday_worker_position_history_data` is empty (NULL), in `workday__employee_overview`, `position_id` for '7687e33f1595017a1330268bd456a822' changes from empty to 'd0e0ae2f7be848cb8f19178750a21564' (and 33 more cells).
  - case 243: `null-column` input '<all NULL>' in `workday_worker_position_history_data._fivetran_start` (changed)
  - workday__employee_overview: row 2, position_id: '' -> 'd0e0ae2f7be848cb8f19178750a21564'
  - workday__employee_overview: row 2, business_title: '' -> 'true'

Proof ID `f7ba5178df435727` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/workday@v0.1.1/out/integration_tests_dbt_project/proof.json`
