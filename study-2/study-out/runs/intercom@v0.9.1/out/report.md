## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | INCONCLUSIVE | not exercisable with this data: no input reaches what the change touched ('team'), so identical output proves nothing about it; add rows that have it |

Not checked: `.github/PULL_REQUEST_TEMPLATE/maintainer_pull_request_template.md` (documentation); `CHANGELOG.md` (documentation)

---

### `integration_tests (dbt project)`


`integration_tests`: commit `244abaab0e4b` (original) vs working tree (fix); changed: `.github/PULL_REQUEST_TEMPLATE/maintainer_pull_request_template.md`, `.github/workflows/auto-release.yml`, `CHANGELOG.md`, `dbt_project.yml`, `integration_tests/dbt_project.yml` and 1 more. dbt project: changed `intercom__conversation_enhanced`; compared `intercom__admin_metrics`, `intercom__company_metrics`, `intercom__conversation_enhanced`, `intercom__conversation_metrics`; SQL on warehouse; tables `admin_data` (admin_data.csv), `contact_company_history_data` (contact_company_history_data.csv), `team_admin_data` (team_admin_data.csv), `contact_tag_history_data` (contact_tag_history_data.csv), `conversation_contact_history_data` (conversation_contact_history_data.csv), `conversation_part_history_data` (conversation_part_history_data.csv), `contact_history_data` (contact_history_data.csv), `tag_data` (tag_data.csv), `conversation_history_data` (conversation_history_data.csv), `company_tag_history_data` (company_tag_history_data.csv), `company_history_data` (company_history_data.csv), `team_data` (team_data.csv), `conversation_tag_history_data` (conversation_tag_history_data.csv)

| Check | Result |
|---|---|
| Security | not checked (attack payloads turned off) |
| Data unchanged | PASS: 278 of 278 comparable valid inputs give the same output |
| Needs review | 0 of 22 inputs in review categories (inputs that break your dbt tests (stg_intercom__contact_company_history: not_null(contact_id); stg_intercom__contact_history: not_null(contact_id); stg_intercom__contact_tag_history: not_null(contact_id); stg_intercom__contact_tag_history: not_null(tag_id))) differ |

**Why:** not exercisable with this data: no input reaches what the change touched ('team'), so identical output proves nothing about it; add rows that have it.

Proof ID `c917be00796a4f2d` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/intercom@v0.9.1/out/integration_tests_dbt_project/proof.json`
