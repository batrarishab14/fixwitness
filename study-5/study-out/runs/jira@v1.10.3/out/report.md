## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | INCONCLUSIVE | no valid input could be compared (the original failed on all of them) |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


`integration_tests`: commit `239623f442fb` (original) vs working tree (fix); changed: `.changes/1.10.3.yml`, `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json` and 3 more. dbt project: changed `int_jira__issue_type_parents`; compared `jira__daily_sprint_issue_history`, `jira__issue_enhanced`, `jira__project_enhanced`, `jira__sprint_enhanced`, `jira__user_enhanced`; SQL on warehouse; tables `field_option` (field_option.csv), `issue_multiselect_history` (issue_multiselect_history.csv), `component` (component.csv), `user` (user.csv), `issue` (issue.csv), `field` (field.csv), `status_category` (status_category.csv), `issue_type` (issue_type.csv), `resolution` (resolution.csv), `version` (version.csv), `status` (status.csv), `sprint` (sprint.csv), `project` (project.csv), `priority` (priority.csv), `team` (team.csv), `issue_field_history` (issue_field_history.csv), `comment` (comment.csv)

| Check | Result |
|---|---|
| Security | not checked (attack payloads turned off) |
| Data unchanged | FAIL: 0 of 0 comparable valid inputs give the same output |
| Needs review | 0 of 14 inputs in review categories () differ |

**Why:** no valid input could be compared (the original failed on all of them).

- Note: 308 inputs were left out: on them the original's own output changes from run to run (for example ties in ORDER BY or row_number()), so a difference there is not the change's (cases 000, 002, 003, 004, 005, 006, 007, 008)

Proof ID `c3bec850fb43f294` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/jira@v1.10.3/out/integration_tests_dbt_project/proof.json`
