## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `shopify__daily_shop`, columns `count_fulfillment_attempted_delivery`, `count_fulfillment_delayed`, `count_fulfillment_delivered`, `count_fulfillment_failure`, `count_fulfillment_in_transit`, `count_fulfillment_out_for_delivery`, `count_fulfillment_ready_for_pickup`, `count_fulfillment_picked_up`, `count_fulfillment_label_printed`, `count_fulfillment_label_purchased`, `count_fulfillment_confirmed` appear. |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (new file: there is no original to compare)

---

### `integration_tests (dbt project)`


**The fix changes output on 314 valid inputs.**

For example: If the file is tables as given, in `shopify__daily_shop`, columns `count_fulfillment_attempted_delivery`, `count_fulfillment_delayed`, `count_fulfillment_delivered`, `count_fulfillment_failure`, `count_fulfillment_in_transit`, `count_fulfillment_out_for_delivery`, `count_fulfillment_ready_for_pickup`, `count_fulfillment_picked_up`, `count_fulfillment_label_printed`, `count_fulfillment_label_purchased`, `count_fulfillment_confirmed` appear.

Reproduce it: `fixwitness replay /tmp/rr/out/run1/runs/shopify_v0_13_2/out/integration_tests_dbt_project/proof.json`

Reason code: `SAMPLE_DIFFERS`

Coverage: not exercisable with this data: no input reaches what the change touched ('attempted_delivery', 'blade_runner_returnauthorizations', 'confirmed' and 7 more), so identical output proves nothing about it; add rows that have it

`integration_tests`: commit `76cc365275e5` (original) vs working tree (fix); changed: `.quickstart/quickstart.yml`, `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/index.html` and 9 more. dbt project: changed `shopify__collection_metafields`, `shopify__customer_metafields`, `shopify__customers`, `shopify__daily_shop`, `shopify__order_metafields`, `shopify__product_image_metafields`, `shopify__product_metafields`, `shopify__product_variant_metafields`, `shopify__shop_metafields`, `stg_shopify__fulfillment_event`, `stg_shopify__fulfillment_event_tmp`; compared `shopify__customer_cohorts`, `shopify__customers`, `shopify__daily_shop`; SQL on warehouse; tables `shopify_order_shipping_tax_line_data` (shopify_order_shipping_tax_line_data.csv), `shopify_product_variant_data` (shopify_product_variant_data.csv), `shopify_customer_data` (shopify_customer_data.csv), `shopify_shop_data` (shopify_shop_data.csv), `shopify_transaction_data` (shopify_transaction_data.csv), `shopify_order_discount_code_data` (shopify_order_discount_code_data.csv), `shopify_abandoned_checkout_data` (shopify_abandoned_checkout_data.csv), `shopify_order_line_refund_data` (shopify_order_line_refund_data.csv), `shopify_order_url_tag_data` (shopify_order_url_tag_data.csv), `shopify_order_adjustment_data` (shopify_order_adjustment_data.csv), `shopify_tender_transaction_data` (shopify_tender_transaction_data.csv), `shopify_order_line_data` (shopify_order_line_data.csv), `shopify_refund_data` (shopify_refund_data.csv), `shopify_tax_line_data` (shopify_tax_line_data.csv), `shopify_fulfillment_event_data` (shopify_fulfillment_event_data.csv), `shopify_fulfillment_data` (shopify_fulfillment_data.csv), `shopify_order_data` (shopify_order_data.csv), `shopify_customer_tag_data` (shopify_customer_tag_data.csv), `shopify_order_tag_data` (shopify_order_tag_data.csv), `shopify_order_shipping_line_data` (shopify_order_shipping_line_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 314 comparable valid inputs give the same output |
| Needs review | 6 of 6 inputs in review categories () differ |

**Schema and config changes (read from the manifests, no data):**

- [info] `int_shopify__daily_fulfillment`: model added - new model
- [info] `shopify__collection_metafields`: model added - new model
- [info] `shopify__customer_metafields`: model added - new model
- [info] `shopify__order_metafields`: model added - new model
- [info] `shopify__product_image_metafields`: model added - new model
- [info] `shopify__product_metafields`: model added - new model
- [info] `shopify__product_variant_metafields`: model added - new model
- [info] `shopify__shop_metafields`: model added - new model
- [info] `stg_shopify__fulfillment_event`: model added - new model
- [info] `stg_shopify__fulfillment_event_tmp`: model added - new model
- [medium] `shopify_customer_data`: seed changed - seed file contents changed: every model reading it gets different data
- [medium] `shopify_customer_tag_data`: seed changed - seed file contents changed: every model reading it gets different data
- `int_shopify__daily_fulfillment` reaches: `shopify__daily_shop`
- `shopify__customers` reaches: `shopify__customer_cohorts`
- `shopify__customers__order_aggregates` reaches: `shopify__customer_cohorts`, `shopify__customers`
- `stg_shopify__fulfillment_event` reaches: `int_shopify__daily_fulfillment`, `shopify__daily_shop`
- `stg_shopify__fulfillment_event_tmp` reaches: `int_shopify__daily_fulfillment`, `shopify__daily_shop`, `stg_shopify__fulfillment_event`
- affected but not compared by the data run: `int_shopify__daily_fulfillment`, `shopify__customers__order_aggregates`, `stg_shopify__fulfillment_event`

_Not checked: columns not known (select * and no declared columns), so column changes cannot be seen in: int_shopify__daily_fulfillment, shopify__collection_metafields, shopify__customer_metafields, shopify__customers__order_aggregates, shopify__order_metafields, shopify__product_image_metafields, shopify__product_metafields, shopify__product_variant_metafields, shopify__shop_metafields, stg_shopify__fulfillment_event_tmp; dbt tests, documentation, exposures, grants and hooks; how the warehouse treats a new materialization or type (only the declared change is reported); who queries the changed relations outside dbt (dashboards, other tools)._

**What could go wrong:**

- **Values change.** If the file is tables as given, in `shopify__daily_shop`, columns `count_fulfillment_attempted_delivery`, `count_fulfillment_delayed`, `count_fulfillment_delivered`, `count_fulfillment_failure`, `count_fulfillment_in_transit`, `count_fulfillment_out_for_delivery`, `count_fulfillment_ready_for_pickup`, `count_fulfillment_picked_up`, `count_fulfillment_label_printed`, `count_fulfillment_label_purchased`, `count_fulfillment_confirmed` appear.
  - case 000: `file-structure` input '<tables as given>' (changed)
  - shopify__daily_shop: header: [['date_day', 'shop_id', 'name', 'domain', 'is_deleted', 'currency', 'enabled_presentment_currencies', 'iana_timezone', 'created_at', 'source_relation', 'count_orders',...
  - the same change on 3 more input(s): case 001 (no detail), case 002 (2022-11-19 15:05:15.847000), case 003 (2022-11-19 11:24:24.596000 / 2022-11-...)
- **Values change.** If every `_fivetran_synced` in `shopify_order_shipping_tax_line_data` is empty (NULL), in `shopify__customers`, `customer_tags` for 3588998496353 changes from 'GGPP' to empty.
  - case 004: `null-column` input '<all NULL>' in `shopify_order_shipping_tax_line_data._fivetran_synced` (changed)
  - shopify__customers: row 2, customer_tags: 'GGPP' -> ''
  - shopify__daily_shop: header: [['date_day', 'shop_id', 'name', 'domain', 'is_deleted', 'currency', 'enabled_presentment_currencies', 'iana_timezone', 'created_at', 'source_relation', 'count_orders',...
  - the same change on 3 more input(s): case 005 (0), case 006 (no detail), case 007 (39262114414663)

Proof ID `625ea76c689064df` · re-check with `fixwitness replay /tmp/rr/out/run1/runs/shopify_v0_13_2/out/integration_tests_dbt_project/proof.json`
