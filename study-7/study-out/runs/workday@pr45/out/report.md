## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If a `workday_organization_role_data` row has an empty `organization_id`, in `workday__organization_overview`, the output has 2 rows instead of 3; the row for '9378b36dabd94cc391ef5392166aa00e' is missing. |

Not checked: `CHANGELOG.md` (documentation); `DECISIONLOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code); `models/docs.md` (documentation)

---

### `integration_tests (dbt project)`


**The fix changes output on 289 valid inputs.**

For example: If a `workday_organization_role_data` row has an empty `organization_id`, in `workday__organization_overview`, the output has 2 rows instead of 3; the row for '9378b36dabd94cc391ef5392166aa00e' is missing.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/workday@pr45/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `84f33cbe9f47` (original) vs working tree (fix); changed: `.changes/1.0.4-a2.yml`, `.quickstart/quickstart.yml`, `CHANGELOG.md`, `DECISIONLOG.md`, `README.md` and 24 more. dbt project: changed `int_workday__employee_history`, `workday__employee_overview`, `workday__organization_overview`, `workday__worker_position_org_daily_history`; compared `workday__employee_daily_history`, `workday__employee_overview`, `workday__monthly_summary`, `workday__organization_overview`, `workday__worker_position_org_daily_history`; SQL on warehouse; tables `workday_organization_role_data` (workday_organization_role_data.csv), `workday_personal_information_history_data` (workday_personal_information_history_data.csv), `workday_organization_data` (workday_organization_data.csv), `workday_worker_history_data` (workday_worker_history_data.csv), `workday_worker_position_history_data` (workday_worker_position_history_data.csv), `workday_personal_information_common_data_data` (workday_personal_information_common_data_data.csv), `workday_military_service_data` (workday_military_service_data.csv), `workday_person_contact_email_address_data` (workday_person_contact_email_address_data.csv), `workday_personal_information_ethnicity_data` (workday_personal_information_ethnicity_data.csv), `workday_person_name_data` (workday_person_name_data.csv), `workday_worker_position_organization_history_data` (workday_worker_position_organization_history_data.csv), `workday_country_personal_information_data` (workday_country_personal_information_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 11 of 300 comparable valid inputs give the same output |

**What could go wrong:**

- **Rows added or lost.** If a `workday_organization_role_data` row has an empty `organization_id`, in `workday__organization_overview`, the output has 2 rows instead of 3; the row for '9378b36dabd94cc391ef5392166aa00e' is missing.
  - case 001: `empty` input '' in `workday_organization_role_data.organization_id` (changed); input shrunk to the rows that show it
  - workday__organization_overview: row count: 7 -> 6
  - workday__organization_overview: row 4, worker_id: '7687e33f1595017a1330268bd456a822' -> 'aabbccdd11223344aabbccdd11223344'
- **Rows added or lost.** If `organization_id` repeats the value of another row ('9378b36dabd94cc391ef5392166aa00e'), in `workday__organization_overview`, the output has 3 rows instead of 5; the row for '9378b36dabd94cc391ef5392166aa00e' is missing.
  - case 002: `duplicate` input '9378b36dabd94cc391ef5392166aa00e' in `workday_organization_role_data.organization_id` (changed); input shrunk to the rows that show it
  - workday__organization_overview: row count: 10 -> 8
  - workday__organization_overview: row 4, worker_id: '7687e33f1595017a1330268bd456a822' -> 'aabbccdd11223344aabbccdd11223344'
- **Rows added or lost.** If two `workday_organization_role_data` rows of the same group have `organization_id` = '89e47473254c018ca67096f0d0447c00' and '89E47473254C018CA67096F0D0447C00', in `workday__organization_overview`, the output has 6 rows instead of 7; the row for 'f62f2721e8194dfc9c6feb74cd8eb271' is missing.
  - case 003: `pairs` input '89e47473254c018ca67096f0d0447c00 | 89E47473254C018CA67096F0D0447C00' in `workday_organization_role_data.organization_id` (changed)
  - workday__organization_overview: row count: 7 -> 6
  - workday__organization_overview: row 4, worker_id: '7687e33f1595017a1330268bd456a822' -> 'aabbccdd11223344aabbccdd11223344'
  - the same change on 4 more input(s): case 004 (no detail), case 005 (9378b36dabd94cc391ef5392166aa00e), case 007 (no detail), case 008 (false)
- **Rows added or lost.** If two `workday_organization_role_data` rows of the same group have `role_id` = '89e47473254c018ca67096f0d0447c00' and '89E47473254C018CA67096F0D0447C00', in `workday__organization_overview`, the output has 7 rows instead of 8; the row for 'f62f2721e8194dfc9c6feb74cd8eb271' is missing.
  - case 006: `pairs` input '89e47473254c018ca67096f0d0447c00 | 89E47473254C018CA67096F0D0447C00' in `workday_organization_role_data.role_id` (changed)
  - workday__organization_overview: row count: 8 -> 7
  - workday__organization_overview: row 5, worker_id: '7687e33f1595017a1330268bd456a822' -> 'aabbccdd11223344aabbccdd11223344'

Proof ID `64bd6cf3ba526dd9` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/workday@pr45/out/integration_tests_dbt_project/proof.json`
