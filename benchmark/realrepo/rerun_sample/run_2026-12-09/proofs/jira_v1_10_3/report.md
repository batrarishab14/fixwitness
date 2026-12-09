## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | INCONCLUSIVE | no valid input could be compared (the original failed on all of them) |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**No valid input could be compared (the original failed on all of them).**

Reason code: `NO_COMPARABLE_INPUT`

`integration_tests`: commit `6561415852c3` (original) vs working tree (fix); changed: `.changes/1.10.3.yml`, `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json` and 3 more. dbt project: changed `int_jira__issue_type_parents`; compared `jira__daily_sprint_issue_history`, `jira__issue_enhanced`, `jira__project_enhanced`, `jira__sprint_enhanced`, `jira__user_enhanced`; SQL on warehouse; tables `issue_multiselect_history` (issue_multiselect_history.csv), `status` (status.csv), `project` (project.csv), `field_option` (field_option.csv), `issue_type` (issue_type.csv), `user` (user.csv), `sprint` (sprint.csv), `issue` (issue.csv), `priority` (priority.csv), `component` (component.csv), `field` (field.csv), `team` (team.csv), `status_category` (status_category.csv), `issue_field_history` (issue_field_history.csv), `resolution` (resolution.csv), `version` (version.csv), `comment` (comment.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 0 comparable valid inputs give the same output |
| Needs review | 0 of 2 inputs in review categories () differ |

- Note: ran 64 of 308 cases to stay within 10 minutes (the time budget ran out; one case of every column and category was kept first); give --time-budget a larger number, or 0 for no limit, to run them all
- Note: the original's output changes between two runs on the same input; mask the changing parts with --ignore-pattern
- Note: 64 inputs were left out: on them the original's own output changes from run to run (for example ties in ORDER BY or row_number()), so a difference there is not the change's (cases 000, 001, 002, 003, 004, 005, 006, 007)

Proof ID `282f822f7ed78062` · re-check with `fixwitness replay /tmp/rr/out/run1/runs/jira_v1_10_3/out/integration_tests_dbt_project/proof.json`
