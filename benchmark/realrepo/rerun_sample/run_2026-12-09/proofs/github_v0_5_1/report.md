## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `github__daily_metrics`, `sum_days_issue_open` for '2018-11-24T00:00:00' changes from 2937.1269560185187 to 2937.1269675925923 (and 219 more cells). |

Not checked: `CHANGELOG.md` (documentation)

---

### `integration_tests (dbt project)`


**The fix changes output on 197 valid inputs.**

For example: If the file is tables as given, in `github__daily_metrics`, `sum_days_issue_open` for '2018-11-24T00:00:00' changes from 2937.1269560185187 to 2937.1269675925923 (and 219 more cells).

Reproduce it: `fixwitness replay /tmp/rr/out/run1/runs/github_v0_5_1/out/integration_tests_dbt_project/proof.json`

Reason code: `SAMPLE_DIFFERS`

`integration_tests`: commit `0542fc4bdb31` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `integration_tests/dbt_project.yml`, `models/intermediate/int_github__issue_joined.sql`. dbt project: changed `github__issues`, `github__pull_requests`; compared `github__daily_metrics`, `github__issues`, `github__monthly_metrics`, `github__pull_requests`, `github__quarterly_metrics`, `github__weekly_metrics`; SQL on warehouse; tables `github_team_data` (github_team_data.csv), `github_label_data` (github_label_data.csv), `github_issue_assignee_data` (github_issue_assignee_data.csv), `github_repository_data` (github_repository_data.csv), `github_repo_team_data` (github_repo_team_data.csv), `github_user_data` (github_user_data.csv), `github_issue_comment_data` (github_issue_comment_data.csv), `github_pull_request_data` (github_pull_request_data.csv), `github_issue_label_data` (github_issue_label_data.csv), `github_issue_data` (github_issue_data.csv), `github_pull_request_review_data` (github_pull_request_review_data.csv), `github_issue_closed_history_data` (github_issue_closed_history_data.csv), `github_requested_reviewer_history_data` (github_requested_reviewer_history_data.csv), `github_issue_merged_data` (github_issue_merged_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 3 of 200 comparable valid inputs give the same output |
| Needs review | 40 of 54 inputs in review categories (inputs that break your dbt tests (stg_github__issue: not_null(issue_id); stg_github__issue: unique(issue_id); stg_github__issue_closed_history: unique_combination_of_columns(issue_id, updated_at); stg_github__issue_comment: not_null(issue_comment_id))) differ |

- Note: 56 inputs were left out: on them the original's own output changes from run to run (for example ties in ORDER BY or row_number()), so a difference there is not the change's (cases 054, 074, 170, 173, 174, 176, 177, 179)

**Schema and config changes (read from the manifests, no data):**

- `github__issues` reaches: `github__daily_metrics`, `github__monthly_metrics`, `github__quarterly_metrics`, `github__weekly_metrics`
- `github__pull_requests` reaches: `github__daily_metrics`, `github__monthly_metrics`, `github__quarterly_metrics`, `github__weekly_metrics`
- `int_github__issue_joined` reaches: `github__daily_metrics`, `github__issues`, `github__monthly_metrics`, `github__pull_requests`, `github__quarterly_metrics`, `github__weekly_metrics`
- affected but not compared by the data run: `int_github__issue_joined`

_Not checked: columns not known (select * and no declared columns), so column changes cannot be seen in: int_github__issue_joined; dbt tests, documentation, exposures, grants and hooks; how the warehouse treats a new materialization or type (only the declared change is reported); who queries the changed relations outside dbt (dashboards, other tools)._

**What could go wrong:**

- **Numbers change.** If the file is tables as given, in `github__daily_metrics`, `sum_days_issue_open` for '2018-11-24T00:00:00' changes from 2937.1269560185187 to 2937.1269675925923 (and 219 more cells).
  - case 000: `file-structure` input '<tables as given>' (changed)
  - github__issues: row 1, url_link: 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...' -> 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...
  - github__issues: row 2, url_link: 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...' -> 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...
  - the same change on 1 more input(s): case 001 (a; "b")
- **Values change.** If `id` is the number 0, in `github__issues`, `url_link` for 713211321 changes from 'https://github.com/2463fd7267062bf80a12…' to 'https://github.com/2463fd7267062bf80a12…'.
  - case 002: `numeric-format` input '0' in `github_team_data.id` (changed); input shrunk to the rows that show it
  - github__issues: row 1, url_link: 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...' -> 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...
  - github__issues: row 2, url_link: 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...' -> 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...
- **Values change.** If `id` has extra spaces (' 42 '), in `github__issues`, `url_link` for 713211321 changes from 'https://github.com/2463fd7267062bf80a12…' to 'https://github.com/2463fd7267062bf80a12…' (and 2 more cells).
  - case 003: `whitespace` input ' 42 ' in `github_team_data.id` (changed); input shrunk to the rows that show it
  - github__issues: row 1, url_link: 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...' -> 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...
  - github__issues: row 2, url_link: 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...' -> 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...
- **Numbers change.** If a `github_team_data` row has an empty `name`, in `github__daily_metrics`, `sum_days_issue_open` for '2018-11-24T00:00:00' changes from 2937.1269907407404 to 2937.1270023148154 (and 219 more cells).
  - case 006: `empty` input '' in `github_team_data.name` (changed)
  - github__issues: row 1, url_link: 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...' -> 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...
  - github__issues: row 2, url_link: 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...' -> 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...
  - the same change on 1 more input(s): case 007 (Ünïcødé)
- **Numbers change.** If `name` is 'north-east', in `github__daily_metrics`, `sum_days_issue_open` for '2018-11-24T00:00:00' changes from 2937.127013888889 to 2937.127037037037 (and 219 more cells).
  - case 008: `punctuation` input 'north-east' in `github_team_data.name` (changed)
  - github__issues: row 1, url_link: 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...' -> 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...
  - github__issues: row 2, url_link: 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...' -> 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...
- **Numbers change.** If `name` is 'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx…', in `github__daily_metrics`, `sum_days_issue_open` for '2018-11-24T00:00:00' changes from 2937.127025462963 to 2937.127037037037 (and 219 more cells).
  - case 009: `long` input 'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx...' in `github_team_data.name` (changed)
  - github__issues: row 1, url_link: 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...' -> 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...
  - github__issues: row 2, url_link: 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...' -> 'https://github.com/6e5ef3e6ef42a78ea2e20ed87de04a989e4712e28889db0f0b754341fe...

Proof ID `56761f9bd9f275d8` · re-check with `fixwitness replay /tmp/rr/out/run1/runs/github_v0_5_1/out/integration_tests_dbt_project/proof.json`
