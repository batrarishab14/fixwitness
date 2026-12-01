## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If `id` is the number 0, in `jira__daily_issue_field_history`, `sprint_name` for '2020-11-10' changes from 'Sample Sprint 2, Sample Sprint 2' to 'Sample Sprint 2' (and 30 more cells). |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 240 valid inputs.**

For example: If `id` is the number 0, in `jira__daily_issue_field_history`, `sprint_name` for '2020-11-10' changes from 'Sample Sprint 2, Sample Sprint 2' to 'Sample Sprint 2' (and 30 more cells).

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/jira@pr190/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `7fb3703e36e6` (original) vs working tree (fix); changed: `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json` and 2 more. dbt project: changed `int_jira__pivot_daily_field_history`; compared `jira__daily_issue_field_history`, `jira__daily_sprint_issue_history`, `jira__issue_enhanced`, `jira__project_enhanced`, `jira__sprint_enhanced`, `jira__user_enhanced`; SQL on warehouse; tables `issue` (issue.csv), `priority` (priority.csv), `version` (version.csv), `resolution` (resolution.csv), `component` (component.csv), `issue_field_history` (issue_field_history.csv), `status` (status.csv), `team` (team.csv), `field` (field.csv), `issue_multiselect_history` (issue_multiselect_history.csv), `issue_type` (issue_type.csv), `user` (user.csv), `comment` (comment.csv), `sprint` (sprint.csv), `project` (project.csv), `status_category` (status_category.csv), `field_option` (field_option.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 56 of 296 comparable valid inputs give the same output |
| Needs review | 0 of 2 inputs in review categories () differ |

- Note: 11 inputs were left out: on them the original's own output changes from run to run (for example ties in ORDER BY or row_number()), so a difference there is not the change's (cases 170, 176, 184, 185, 192, 193, 196, 197)

**What could go wrong:**

- **Values change.** If `id` is the number 0, in `jira__daily_issue_field_history`, `sprint_name` for '2020-11-10' changes from 'Sample Sprint 2, Sample Sprint 2' to 'Sample Sprint 2' (and 30 more cells).
  - case 000: `numeric-format` input '0' in `issue.id` (changed); input shrunk to the rows that show it
  - jira__daily_issue_field_history: row 224, sprint: '1, 3, 4' -> '4, 3, 1'
  - jira__daily_issue_field_history: row 224, sprint_name: 'TNGP Sprint 1, Sample Sprint 2, Sample Sprint 2' -> 'TNGP Sprint 1, Sample Sprint 2'
- **Values change.** If an `issue` row has an empty `id`, in `jira__daily_issue_field_history`, `sprint_name` changes from 'Sample Sprint 2, Sample Sprint 2' to 'Sample Sprint 2' (and 30 more cells).
  - case 001: `empty` input '' in `issue.id` (changed); input shrunk to the rows that show it
  - jira__daily_issue_field_history: row 224, sprint: '1, 3, 4' -> '4, 3, 1'
  - jira__daily_issue_field_history: row 224, sprint_name: 'TNGP Sprint 1, Sample Sprint 2, Sample Sprint 2' -> 'TNGP Sprint 1, Sample Sprint 2'
- **Values change.** If `id` repeats the value of another row (10011), in `jira__daily_issue_field_history`, `sprint` changes from '1, 3, 4' to '4, 3, 1' (and 61 more cells).
  - case 002: `duplicate` input '10011' in `issue.id` (changed)
  - jira__daily_issue_field_history: row 224, sprint: '1, 3, 4' -> '4, 3, 1'
  - jira__daily_issue_field_history: row 224, sprint_name: 'TNGP Sprint 1, Sample Sprint 2, Sample Sprint 2' -> 'TNGP Sprint 1, Sample Sprint 2'
  - the same change on 5 more input(s): case 003 (9007199254740993 / 1), case 004 (no detail), case 005 (FALSE), case 006 (FALSE / false), case 007 (no detail)

Proof ID `908412ae61e79ad3` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/jira@pr190/out/integration_tests_dbt_project/proof.json`
