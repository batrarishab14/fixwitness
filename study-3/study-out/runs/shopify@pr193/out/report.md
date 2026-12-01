## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `shopify__order_lines`, `subtotal_net_refunds` for 5699743678561 changes from empty to 4.4 (and 2 more cells). |

Not checked: `docs/catalog.json` (not code); `docs/manifest.json` (not code); `integration_tests/unit_tests/order_line_subtotal.py` (new file: there is no original to compare)

---

### `integration_tests (dbt project)`


**The fix changes output on 288 valid inputs.**

For example: If the file is tables as given, in `shopify__order_lines`, `subtotal_net_refunds` for 5699743678561 changes from empty to 4.4 (and 2 more cells).

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/shopify@pr193/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `c87deb7953d0` (original) vs working tree (fix); changed: `.changes/1.11.1.yml`, `.github/workflows/test-order-line-subtotal.yml`, `docs/catalog.json`, `docs/manifest.json`, `integration_tests/tests/integrity/order_line_subtotal_net_refunds.sql` and 3 more. dbt project: changed `shopify__order_lines`; compared `shopify__daily_shop`, `shopify__order_lines`, `shopify__products`; SQL on warehouse; tables `shopify_order_line_data` (shopify_order_line_data.csv), `shopify_order_shipping_line_data` (shopify_order_shipping_line_data.csv), `shopify_order_adjustment_data` (shopify_order_adjustment_data.csv), `shopify_fulfillment_data` (shopify_fulfillment_data.csv), `shopify_order_data` (shopify_order_data.csv), `shopify_order_shipping_tax_line_data` (shopify_order_shipping_tax_line_data.csv), `shopify_refund_data` (shopify_refund_data.csv), `shopify_shop_data` (shopify_shop_data.csv), `shopify_discount_allocation_data` (shopify_discount_allocation_data.csv), `shopify_collection_product_data` (shopify_collection_product_data.csv), `shopify_tax_line_data` (shopify_tax_line_data.csv), `shopify_abandoned_checkout_data` (shopify_abandoned_checkout_data.csv), `shopify_order_line_refund_data` (shopify_order_line_refund_data.csv), `shopify_metafield_data` (shopify_metafield_data.csv), `shopify_order_url_tag_data` (shopify_order_url_tag_data.csv), `shopify_order_discount_code_data` (shopify_order_discount_code_data.csv), `shopify_product_variant_data` (shopify_product_variant_data.csv), `shopify_order_tag_data` (shopify_order_tag_data.csv), `shopify_product_media_data` (shopify_product_media_data.csv), `shopify_product_data` (shopify_product_data.csv), `shopify_product_tag_data` (shopify_product_tag_data.csv), `shopify_collection_data` (shopify_collection_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 288 comparable valid inputs give the same output |
| Not comparable | 16 valid inputs made the original fail too |
| Needs review | 4 of 4 inputs in review categories () differ |

- Note: 16 valid inputs could not be compared because the original failed on them

**What could go wrong:**

- **Numbers change.** If the file is tables as given, in `shopify__order_lines`, `subtotal_net_refunds` for 5699743678561 changes from empty to 4.4 (and 2 more cells).
  - case 000: `file-structure` input '<tables as given>' (changed)
  - shopify__order_lines: row 1, subtotal_net_refunds: '' -> '4.4'
  - shopify__order_lines: row 2, subtotal_net_refunds: '' -> '2.8'
- **Numbers change.** If `name` is 'a; "b"', in `shopify__order_lines`, `subtotal_net_refunds` for 5699743678561 changes from -1238 to -1255.6 (and 2 more cells).
  - case 001: `delimiter-mix` input 'a; "b"' in `shopify_order_line_data.name` (changed)
  - shopify__order_lines: row 1, subtotal_net_refunds: '-1238' -> '-1255.6'
  - shopify__order_lines: row 2, subtotal_net_refunds: '-818' -> '-830.7'
  - the same change on 1 more input(s): case 002 (a; "b")
- **Numbers change.** If `order_id` is the number 0, in `shopify__order_lines`, `subtotal_net_refunds` for 5699758784609 changes from 12 to 2.8.
  - case 003: `numeric-format` input '0' in `shopify_order_line_data.order_id` (changed); input shrunk to the rows that show it
  - shopify__order_lines: row 1, subtotal_net_refunds: '-1238' -> '-1255.6'
  - shopify__order_lines: row 2, subtotal_net_refunds: '-818' -> '-830.7'
- **Numbers change.** If `order_id` repeats the value of another row (2669509541985), in `shopify__order_lines`, `subtotal_net_refunds` for 5699743678561 changes from 7 to 4.4 (and 1 more cell).
  - case 005: `duplicate` input '2669509541985' in `shopify_order_line_data.order_id` (changed); input shrunk to the rows that show it
  - shopify__order_lines: row 1, subtotal_net_refunds: '-1238' -> '-1255.6'
  - shopify__order_lines: row 2, subtotal_net_refunds: '-818' -> '-830.7'
- **Numbers change.** If two `shopify_order_line_data` rows of the same group have `order_id` = 9007199254740993 and 1, in `shopify__order_lines`, `subtotal_net_refunds` for 5708321914977 changes from 5 to 5.6.
  - case 006: `pairs` input '9007199254740993 | 1' in `shopify_order_line_data.order_id` (changed); input shrunk to the rows that show it
  - shopify__order_lines: row 1, subtotal_net_refunds: '-1238' -> '-1255.6'
  - shopify__order_lines: row 2, subtotal_net_refunds: '-1648' -> '-1660.7'
- **Numbers change.** If `id` is the number 0, in `shopify__order_lines`, `subtotal_net_refunds` for 0 changes from 12 to 2.8 (and 2 more cells).
  - case 007: `numeric-format` input '0' in `shopify_order_line_data.id` (changed)
  - shopify__order_lines: row 1, subtotal_net_refunds: '12' -> '2.8'
  - shopify__order_lines: row 2, subtotal_net_refunds: '-1238' -> '-1255.6'
- **Numbers change.** If a `shopify_order_line_data` row has an empty `id`, in `shopify__order_lines`, `subtotal_net_refunds` changes from 12 to 2.8 (and 2 more cells).
  - case 008: `empty` input '' in `shopify_order_line_data.id` (changed)
  - shopify__order_lines: row 1, subtotal_net_refunds: '12' -> '2.8'
  - shopify__order_lines: row 2, subtotal_net_refunds: '-1238' -> '-1255.6'

Proof ID `a8c916a2ece7b2bc` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/shopify@pr193/out/integration_tests_dbt_project/proof.json`
