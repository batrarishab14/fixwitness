## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | INCONCLUSIVE | not exercisable with this data: no input reaches what the change touched ('%assignment%', 'assignment', 'comment' and 2 more), so identical output proves nothing about it; add rows that have it |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code); `integration_tests/requirements.txt` (not code)

---

### `integration_tests (dbt project)`


`integration_tests`: commit `a9a78d5e16e4` (original) vs working tree (fix); changed: `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json` and 6 more. dbt project: changed `int_intercom__conversation_part_aggregates`, `int_intercom__conversation_part_events`, `int_intercom__conversation_string_aggregates`, `intercom__conversation_enhanced`, `intercom__conversation_metrics`; compared `intercom__admin_metrics`, `intercom__company_metrics`, `intercom__conversation_enhanced`, `intercom__conversation_metrics`; SQL on warehouse; tables `admin_data` (admin_data.csv), `contact_company_history_data` (contact_company_history_data.csv), `team_admin_data` (team_admin_data.csv), `contact_tag_history_data` (contact_tag_history_data.csv), `conversation_part_history_data` (conversation_part_history_data.csv), `contact_history_data` (contact_history_data.csv), `tag_data` (tag_data.csv), `conversation_history_data` (conversation_history_data.csv), `company_tag_history_data` (company_tag_history_data.csv), `company_history_data` (company_history_data.csv), `team_data` (team_data.csv), `conversation_tag_history_data` (conversation_tag_history_data.csv)

| Check | Result |
|---|---|
| Security | not checked (attack payloads turned off) |
| Data unchanged | PASS: 284 of 284 comparable valid inputs give the same output |
| Needs review | 0 of 16 inputs in review categories (inputs that break your dbt tests (stg_intercom__contact_company_history: not_null(contact_id); stg_intercom__contact_history: not_null(contact_id); stg_intercom__contact_tag_history: not_null(contact_id); stg_intercom__contact_tag_history: not_null(tag_id))) differ |

**Why:** not exercisable with this data: no input reaches what the change touched ('%assignment%', 'assignment', 'comment' and 2 more), so identical output proves nothing about it; add rows that have it.

Proof ID `40e44c17db9ddb57` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/intercom@v1.1.0/out/integration_tests_dbt_project/proof.json`
