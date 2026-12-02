## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `shopify__customer_metafields`, columns `metafield_star_wars_firstname`, `metafield_star_wars_fullname`, `metafield_star_wars_isjedi`, `metafield_star_wars_lastname` disappear. |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 308 valid inputs.**

For example: If the file is tables as given, in `shopify__customer_metafields`, columns `metafield_star_wars_firstname`, `metafield_star_wars_fullname`, `metafield_star_wars_isjedi`, `metafield_star_wars_lastname` disappear.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/shopify@v0.16.1/out/integration_tests_dbt_project/proof.json`

Reason code: `SAMPLE_DIFFERS`

Coverage: not exercisable with this data: no input reaches what the change touched ('avengers_howmany', 'avengers_wherearethey', 'blade_runner_returnauthorizations' and 12 more), so identical output proves nothing about it; add rows that have it

`integration_tests`: commit `0f418b67cc03` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json`, `integration_tests/ci/sample.profiles.yml` and 10 more. dbt project: changed `shopify__customer_metafields`, `shopify__order_metafields`, `shopify__product_image_metafields`, `shopify__product_variant_metafields`; compared `shopify__customer_metafields`, `shopify__order_metafields`, `shopify__product_image_metafields`, `shopify__product_variant_metafields`; SQL on warehouse; tables `shopify_metafield_data` (shopify_metafield_data.csv), `shopify_product_variant_data` (shopify_product_variant_data.csv), `shopify_order_data` (shopify_order_data.csv), `shopify_product_image_data` (shopify_product_image_data.csv), `shopify_customer_data` (shopify_customer_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 308 comparable valid inputs give the same output |

**What could go wrong:**

- **Values change.** If the file is tables as given, in `shopify__customer_metafields`, columns `metafield_star_wars_firstname`, `metafield_star_wars_fullname`, `metafield_star_wars_isjedi`, `metafield_star_wars_lastname` disappear.
  - case 000: `file-structure` input '<tables as given>' (changed)
  - shopify__customer_metafields: header: [['customer_id', 'email', 'first_name', 'last_name', 'orders_count', 'default_address_id', 'phone', 'account_state', 'is_tax_exempt', 'total_spent', 'is_verifi...
  - shopify__order_metafields: header: [['order_id', 'user_id', 'total_discounts', 'total_discounts_set', 'total_line_items_price', 'total_line_items_price_set', 'total_price', 'total_price_set', 'tota...
  - the same change on 7 more input(s): case 001 (0), case 002 (no detail), case 003 (5445055), case 004 (9007199254740993 / 1), case 005 (no detail), ...

Proof ID `959cb9103461fa61` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/shopify@v0.16.1/out/integration_tests_dbt_project/proof.json`
