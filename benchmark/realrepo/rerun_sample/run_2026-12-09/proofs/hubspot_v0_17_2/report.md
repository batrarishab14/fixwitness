## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, the fix no longer produces `hubspot__daily_ticket_history`. |

Not checked: `.buildkite/scripts/run_models.sh` (CI configuration); `.github/PULL_REQUEST_TEMPLATE/maintainer_pull_request_template.md` (documentation); `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code); `integration_tests/requirements.txt` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 286 valid inputs.**

For example: If the file is tables as given, the fix no longer produces `hubspot__daily_ticket_history`.

Reproduce it: `fixwitness replay /tmp/rr/out/run1/runs/hubspot_v0_17_2/out/integration_tests_dbt_project/proof.json`

Reason code: `SAMPLE_DIFFERS`

`integration_tests`: commit `539d383fc19e` (original) vs working tree (fix); changed: `.buildkite/scripts/run_models.sh`, `.github/PULL_REQUEST_TEMPLATE/maintainer_pull_request_template.md`, `.github/workflows/check_docs.yml`, `CHANGELOG.md`, `README.md` and 9 more. dbt project: changed `hubspot__daily_ticket_history`, `hubspot__tickets`, `int_hubspot__daily_ticket_history`, `int_hubspot__pivot_daily_ticket_history`, `int_hubspot__scd_daily_ticket_history`, `int_hubspot__ticket_calendar_spine`; compared `hubspot__daily_ticket_history`, `hubspot__tickets`; SQL on warehouse; tables `engagement_data` (engagement_data.csv), `ticket_engagement_data` (ticket_engagement_data.csv), `ticket_contact_data` (ticket_contact_data.csv), `engagement_deal_data` (engagement_deal_data.csv), `engagement_company_data` (engagement_company_data.csv), `ticket_company_data` (ticket_company_data.csv), `ticket_pipeline_data` (ticket_pipeline_data.csv), `ticket_data` (ticket_data.csv), `company_data` (company_data.csv), `ticket_property_history_data` (ticket_property_history_data.csv), `engagement_contact_data` (engagement_contact_data.csv), `ticket_pipeline_stage_data` (ticket_pipeline_stage_data.csv), `owner_data` (owner_data.csv), `contact_data` (contact_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 286 comparable valid inputs give the same output |
| Needs review | 22 of 22 inputs in review categories () differ |

**Schema and config changes (read from the manifests, no data):**

- [high] `hubspot__daily_ticket_history`: model removed - model no longer exists; anything reading it breaks
- [high] `hubspot__tickets`: model removed - model no longer exists; anything reading it breaks
- [high] `int_hubspot__daily_ticket_history`: model removed - model no longer exists; anything reading it breaks
- [high] `int_hubspot__pivot_daily_ticket_history`: model removed - model no longer exists; anything reading it breaks
- [high] `int_hubspot__scd_daily_ticket_history`: model removed - model no longer exists; anything reading it breaks
- [high] `int_hubspot__ticket_calendar_spine`: model removed - model no longer exists; anything reading it breaks
- [medium] `ticket_data`: seed changed - seed file contents changed: every model reading it gets different data
- [high] `int_hubspot__daily_ticket_history`: removed model has readers - still read by hubspot__daily_ticket_history, int_hubspot__pivot_daily_ticket_history, int_hubspot__scd_daily_ticket_history in the old project
- [high] `int_hubspot__pivot_daily_ticket_history`: removed model has readers - still read by hubspot__daily_ticket_history, int_hubspot__scd_daily_ticket_history in the old project
- [high] `int_hubspot__scd_daily_ticket_history`: removed model has readers - still read by hubspot__daily_ticket_history in the old project
- [high] `int_hubspot__ticket_calendar_spine`: removed model has readers - still read by hubspot__daily_ticket_history in the old project
- `int_hubspot__daily_ticket_history` reaches: `hubspot__daily_ticket_history`, `int_hubspot__pivot_daily_ticket_history`, `int_hubspot__scd_daily_ticket_history`
- `int_hubspot__pivot_daily_ticket_history` reaches: `hubspot__daily_ticket_history`, `int_hubspot__scd_daily_ticket_history`
- `int_hubspot__scd_daily_ticket_history` reaches: `hubspot__daily_ticket_history`
- `int_hubspot__ticket_calendar_spine` reaches: `hubspot__daily_ticket_history`
- affected but not compared by the data run: `int_hubspot__pivot_daily_ticket_history`, `int_hubspot__scd_daily_ticket_history`

_Not checked: dbt tests, documentation, exposures, grants and hooks; how the warehouse treats a new materialization or type (only the declared change is reported); who queries the changed relations outside dbt (dashboards, other tools)._

**What could go wrong:**

- **Rows added or lost.** If the file is tables as given, the fix no longer produces `hubspot__daily_ticket_history`.
  - case 000: `file-structure` input '<tables as given>' (changed)
  - hubspot__daily_ticket_history: only in the original's output
  - hubspot__tickets: only in the original's output
  - the same change on 7 more input(s): case 001 (0), case 003 (9007199254740993 / 1), case 004 (no detail), case 006 (no detail), case 009 (all NULL), ...

Proof ID `b4d9dcc1e135639b` · re-check with `fixwitness replay /tmp/rr/out/run1/runs/hubspot_v0_17_2/out/integration_tests_dbt_project/proof.json`
