## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `stg_shopify__abandoned_checkout_discount_code`, column `index` disappears. |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 251 valid inputs.**

For example: If the file is tables as given, in `stg_shopify__abandoned_checkout_discount_code`, column `index` disappears.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/shopify_source@v0.8.1/out/integration_tests_dbt_project/proof.json`

Reason code: `SAMPLE_DIFFERS`

`integration_tests`: commit `25153c1e9ef1` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json`, `docs/run_results.json` and 4 more. dbt project: changed `stg_shopify__abandoned_checkout_discount_code`; compared `stg_shopify__abandoned_checkout_discount_code`; SQL on warehouse; tables `shopify_abandoned_checkout_discount_code_data` (shopify_abandoned_checkout_discount_code_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 251 comparable valid inputs give the same output |
| Not comparable | 49 valid inputs made the original fail too |

- Note: 49 valid inputs could not be compared because the original failed on them

**What could go wrong:**

- **Values change.** If the file is tables as given, in `stg_shopify__abandoned_checkout_discount_code`, column `index` disappears.
  - case 000: `file-structure` input '<tables as given>' (changed)
  - stg_shopify__abandoned_checkout_discount_code: header: [['checkout_id', 'code', 'discount_id', 'amount', 'type', 'created_at', 'updated_at', '_fivetran_synced', 'source_relation', 'index']] -> [['c...
  - the same change on 7 more input(s): case 001 (sample as given), case 002 (header only), case 003 (extra column at the end), case 004 (extra column at the start), case 005 (columns in reverse order), ...

Proof ID `57bf7c4ca13f8ce8` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/shopify_source@v0.8.1/out/integration_tests_dbt_project/proof.json`
