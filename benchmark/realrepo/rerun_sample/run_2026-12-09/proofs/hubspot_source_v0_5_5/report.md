## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | On the sample as given, the fix no longer produces `stg_hubspot__deal_contact`. |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation)

---

### `integration_tests (dbt project)`


**The fix changes output on 63 valid inputs.**

For example: On the sample as given, the fix no longer produces `stg_hubspot__deal_contact`.

Reproduce it: `fixwitness replay /tmp/rr/out/run1/runs/hubspot_source_v0_5_5/out/integration_tests_dbt_project/proof.json`

Reason code: `SAMPLE_DIFFERS`

`integration_tests`: commit `f21b36f384cb` (original) vs working tree (fix); changed: `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `integration_tests/dbt_project.yml`, `integration_tests/seeds/deal_contact_data.csv` and 3 more. dbt project: changed `stg_hubspot__deal_contact`, `stg_hubspot__deal_contact_tmp`; compared `stg_hubspot__deal_contact`; SQL on warehouse; tables `deal_contact_data` (deal_contact_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 63 comparable valid inputs give the same output |

**Schema and config changes (read from the manifests, no data):**

- [high] `stg_hubspot__deal_contact`: model removed - model no longer exists; anything reading it breaks
- [high] `stg_hubspot__deal_contact_tmp`: model removed - model no longer exists; anything reading it breaks
- [high] `deal_contact_data`: model removed - no longer exists; anything reading it breaks
- [high] `stg_hubspot__deal_contact_tmp`: removed model has readers - still read by stg_hubspot__deal_contact in the old project
- [high] `deal_contact_data`: removed model has readers - still read by stg_hubspot__deal_contact, stg_hubspot__deal_contact_tmp in the old project
- `stg_hubspot__deal_contact_tmp` reaches: `stg_hubspot__deal_contact`
- `deal_contact_data` reaches: `stg_hubspot__deal_contact`, `stg_hubspot__deal_contact_tmp`
- affected but not compared by the data run: `stg_hubspot__deal_contact_tmp`

_Not checked: dbt tests, documentation, exposures, grants and hooks; how the warehouse treats a new materialization or type (only the declared change is reported); who queries the changed relations outside dbt (dashboards, other tools)._

**What could go wrong:**

- **Rows added or lost.** On the sample as given, the fix no longer produces `stg_hubspot__deal_contact`.
  - case 000: `file-structure` input '<sample as given>' in `deal_contact_data` (changed)
  - stg_hubspot__deal_contact: only in the original's output
  - the same change on 7 more input(s): case 001 (header only), case 002 (extra column at the end), case 003 (extra column at the start), case 004 (columns in reverse order), case 005 (first column moved to the end), ...

Proof ID `0e22e6299b1fe3bf` · re-check with `fixwitness replay /tmp/rr/out/run1/runs/hubspot_source_v0_5_5/out/integration_tests_dbt_project/proof.json`
