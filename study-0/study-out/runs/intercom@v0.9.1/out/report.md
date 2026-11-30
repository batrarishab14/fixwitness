## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If `id` is 'a; "b"', in `intercom__admin_metrics`, `total_conversations_closed` for 4077639 changes from 2 to 9 (and 1 more cell). |

Not checked: `.github/PULL_REQUEST_TEMPLATE/maintainer_pull_request_template.md` (documentation); `CHANGELOG.md` (documentation)

---

### `integration_tests (dbt project)`


`integration_tests`: commit `244abaab0e4b` (original) vs working tree (fix); changed: `.github/PULL_REQUEST_TEMPLATE/maintainer_pull_request_template.md`, `.github/workflows/auto-release.yml`, `CHANGELOG.md`, `dbt_project.yml`, `integration_tests/dbt_project.yml` and 1 more. dbt project: changed `intercom__conversation_enhanced`; compared `intercom__admin_metrics`, `intercom__company_metrics`, `intercom__conversation_enhanced`, `intercom__conversation_metrics`; SQL on warehouse; tables `contact_history_data` (contact_history_data.csv), `company_history_data` (company_history_data.csv), `contact_tag_history_data` (contact_tag_history_data.csv), `contact_company_history_data` (contact_company_history_data.csv), `conversation_tag_history_data` (conversation_tag_history_data.csv), `team_admin_data` (team_admin_data.csv), `admin_data` (admin_data.csv), `conversation_history_data` (conversation_history_data.csv), `conversation_contact_history_data` (conversation_contact_history_data.csv), `company_tag_history_data` (company_tag_history_data.csv), `team_data` (team_data.csv), `tag_data` (tag_data.csv), `conversation_part_history_data` (conversation_part_history_data.csv)

| Check | Result |
|---|---|
| Security | not checked (attack payloads turned off) |
| Data unchanged | FAIL: 1 of 278 comparable valid inputs give the same output |
| Needs review | 20 of 22 inputs in review categories (inputs that break your dbt tests (stg_intercom__contact_company_history: not_null(contact_id); stg_intercom__contact_history: not_null(contact_id); stg_intercom__contact_tag_history: not_null(contact_id); stg_intercom__contact_tag_history: not_null(tag_id))) differ |

**Why:** the fix changes output on 277 valid inputs.

**What could go wrong:**

- **Numbers change.** If `id` is 'a; "b"', in `intercom__admin_metrics`, `total_conversations_closed` for 4077639 changes from 2 to 9 (and 1 more cell).
  - case 001: `delimiter-mix` input 'a; "b"' in `contact_history_data.id` (changed)
  - intercom__admin_metrics: row 1, total_conversations_closed: '2' -> '9'
  - intercom__admin_metrics: row 1, average_conversation_parts: '4.50' -> '4.56'
- **Numbers change.** If `name` is 'a; "b"', in `intercom__admin_metrics`, `total_conversations_closed` for 4077639 changes from 2 to 9 (and 1 more cell).
  - case 002: `delimiter-mix` input 'a; "b"' in `contact_history_data.name` (changed)
  - intercom__admin_metrics: row 1, total_conversations_closed: '2' -> '9'
  - intercom__admin_metrics: row 1, average_conversation_parts: '4.50' -> '4.56'
- **Rows added or lost.** If `id` is 'Ünïcødé', in `intercom__conversation_enhanced`, the output has 2 rows instead of 1; a new row for 156643300001311 appears.
  - case 004: `unicode` input 'Ünïcødé' in `contact_history_data.id` (changed); input shrunk to the rows that show it
  - intercom__admin_metrics: row 1, total_conversations_closed: '2' -> '9'
  - intercom__admin_metrics: row 1, average_conversation_parts: '4.50' -> '4.56'
- **Rows added or lost.** If `id` is 'north-east', in `intercom__conversation_enhanced`, the output has 5 rows instead of 1; a new row for 156643300001311 appears.
  - case 005: `punctuation` input 'north-east' in `contact_history_data.id` (changed); input shrunk to the rows that show it
  - intercom__admin_metrics: row 1, total_conversations_closed: '2' -> '9'
  - intercom__admin_metrics: row 1, average_conversation_parts: '4.50' -> '4.56'
- **Numbers change.** If `id` is 'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx…', in `intercom__admin_metrics`, `total_conversations_closed` for 4077639 changes from 2 to 9 (and 1 more cell).
  - case 006: `long` input 'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx...' in `contact_history_data.id` (changed)
  - intercom__admin_metrics: row 1, total_conversations_closed: '2' -> '9'
  - intercom__admin_metrics: row 1, average_conversation_parts: '4.50' -> '4.56'
- **Numbers change.** If `id` is 'comma, inside', in `intercom__admin_metrics`, `total_conversations_closed` for 4077639 changes from 2 to 9 (and 1 more cell).
  - case 007: `csv-structure` input 'comma, inside' in `contact_history_data.id` (changed)
  - intercom__admin_metrics: row 1, total_conversations_closed: '2' -> '9'
  - intercom__admin_metrics: row 1, average_conversation_parts: '4.50' -> '4.56'
- **Numbers change.** If `id` is 'O'Brien', in `intercom__admin_metrics`, `total_conversations_closed` for 4077639 changes from 2 to 9 (and 1 more cell).
  - case 008: `quotes` input "O'Brien" in `contact_history_data.id` (changed)
  - intercom__admin_metrics: row 1, total_conversations_closed: '2' -> '9'
  - intercom__admin_metrics: row 1, average_conversation_parts: '4.50' -> '4.56'
- **Numbers change.** If `id` repeats the value of another row ('5f19187f9c0ca3ba4e5f85a4'), in `intercom__admin_metrics`, `total_conversations_closed` for 4077639 changes from 2 to 9 (and 1 more cell).
  - case 009: `duplicate` input '5f19187f9c0ca3ba4e5f85a4' in `contact_history_data.id` (changed)
  - intercom__admin_metrics: row 1, total_conversations_closed: '2' -> '9'
  - intercom__admin_metrics: row 1, average_conversation_parts: '4.50' -> '4.56'

Proof ID `cca1b5469fd19047` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/intercom@v0.9.1/out/integration_tests_dbt_project/proof.json`
