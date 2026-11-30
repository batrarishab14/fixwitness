## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If `message_data` is 'a; "b"', the fix fails (fixwitness.sqlrun: query failed: InvalidTextRepresentation: invalid input syntax for type json) while the original runs. |

Not checked: `.github/PULL_REQUEST_TEMPLATE/maintainer_pull_request_template.md` (documentation); `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 4 valid inputs.**

For example: If `message_data` is 'a; "b"', the fix fails (fixwitness.sqlrun: query failed: InvalidTextRepresentation: invalid input syntax for type json) while the original runs.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/fivetran_log@v1.4.1/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `be9ee6b7fdb0` (original) vs working tree (fix); changed: `.github/PULL_REQUEST_TEMPLATE/maintainer_pull_request_template.md`, `.github/workflows/auto-release.yml`, `.quickstart/quickstart.yml`, `CHANGELOG.md`, `dbt_project.yml` and 6 more. dbt project: changed `fivetran_platform__audit_user_activity`; compared `fivetran_platform__audit_user_activity`; SQL on warehouse; tables `connector` (connector.csv), `destination` (destination.csv), `destination_membership` (destination_membership.csv), `user` (user.csv), `log` (log.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 258 of 262 comparable valid inputs give the same output |
| Needs review | 5 of 40 inputs in review categories () differ |

**What could go wrong:**

- **The job fails.** If `message_data` is 'a; "b"', the fix fails (fixwitness.sqlrun: query failed: InvalidTextRepresentation: invalid input syntax for type json) while the original runs.
  - case 242: `delimiter-mix` input 'a; "b"' in `log.message_data` (after-failed)
  - CONTEXT:  JSON data, line 1: a...
- **The job fails.** If `message_data` is 'comma, inside', the fix fails (fixwitness.sqlrun: query failed: InvalidTextRepresentation: invalid input syntax for type json) while the original runs.
  - case 274: `csv-structure` input 'comma, inside' in `log.message_data` (after-failed)
  - CONTEXT:  JSON data, line 1: comma...
- **The job fails.** If `message_data` is 'has failed', the fix fails (fixwitness.sqlrun: query failed: InvalidTextRepresentation: invalid input syntax for type json) while the original runs.
  - case 300: `precondition-pair` input 'has failed' in `log.message_data` (after-failed)
  - CONTEXT:  JSON data, line 1: has...
- **The job fails.** If `message_data` is 'has succeeded', the fix fails (fixwitness.sqlrun: query failed: InvalidTextRepresentation: invalid input syntax for type json) while the original runs.
  - case 301: `precondition-pair` input 'has succeeded' in `log.message_data` (after-failed)
  - CONTEXT:  JSON data, line 1: has...

Proof ID `0d8f329ce882d4ba` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/fivetran_log@v1.4.1/out/integration_tests_dbt_project/proof.json`
