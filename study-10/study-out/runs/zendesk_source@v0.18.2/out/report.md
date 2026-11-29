## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If `actor_id` is 'agent', the fix fails (fixwitness.sqlrun: query failed: InvalidTextRepresentation: invalid input syntax for type bigint: "") while the original runs. |

Not checked: `.github/PULL_REQUEST_TEMPLATE/maintainer_pull_request_template.md` (documentation); `.gitignore` (not code); `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 2 valid inputs.**

For example: If `actor_id` is 'agent', the fix fails (fixwitness.sqlrun: query failed: InvalidTextRepresentation: invalid input syntax for type bigint: "") while the original runs.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/zendesk_source@v0.18.2/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `c2d0a39c34f1` (original) vs working tree (fix); changed: `.github/PULL_REQUEST_TEMPLATE/maintainer_pull_request_template.md`, `.github/workflows/auto-release.yml`, `.github/workflows/generate-docs.yml`, `.gitignore`, `CHANGELOG.md` and 8 more. dbt project: changed `stg_zendesk__ticket_chat_event`; compared `stg_zendesk__ticket_chat_event`; SQL on warehouse; tables `ticket_chat_event_data` (ticket_chat_event_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 247 of 249 comparable valid inputs give the same output |
| Not comparable | 55 valid inputs made the original fail too |

- Note: 55 valid inputs could not be compared because the original failed on them

**What could go wrong:**

- **The job fails.** If `actor_id` is 'agent', the fix fails (fixwitness.sqlrun: query failed: InvalidTextRepresentation: invalid input syntax for type bigint: "") while the original runs.
  - case 302: `precondition-pair` input 'agent' in `ticket_chat_event_data.actor_id` (after-failed); input shrunk to the rows that show it
  - the fix failed where the original worked: fixwitness.sqlrun: query failed: InvalidTextRepresentation: invalid input syntax for type bigint: ""
- **The job fails.** If `actor_id` is 'agent:', the fix fails (fixwitness.sqlrun: query failed: InvalidTextRepresentation: invalid input syntax for type bigint: "") while the original runs.
  - case 303: `precondition-pair` input 'agent:' in `ticket_chat_event_data.actor_id` (after-failed); input shrunk to the rows that show it
  - the fix failed where the original worked: fixwitness.sqlrun: query failed: InvalidTextRepresentation: invalid input syntax for type bigint: ""

Proof ID `52c38ee9deece1db` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/zendesk_source@v0.18.2/out/integration_tests_dbt_project/proof.json`
