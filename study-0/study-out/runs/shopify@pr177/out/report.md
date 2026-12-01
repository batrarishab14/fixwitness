## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If `kind` is 'capture', in `shopify_gql__customer_emails`, `avg_order_value` for 'bea81c1795a612d8fc3a232b156467aa' changes from 99.985 to 199.97. |

---

### `integration_tests (dbt project)`


**The fix changes output on 1 valid inputs.**

For example: If `kind` is 'capture', in `shopify_gql__customer_emails`, `avg_order_value` for 'bea81c1795a612d8fc3a232b156467aa' changes from 99.985 to 199.97.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/shopify@pr177/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `03e91d7aeb83` (original) vs working tree (fix); changed: `models/graphql/intermediate/int_shopify_gql__customers_order_aggregates.sql`, `models/graphql/intermediate/int_shopify_gql__emails_order_aggregates.sql`. dbt project: changed `shopify_gql__customer_emails`, `shopify_gql__customers`; compared `shopify_gql__customer_cohorts`, `shopify_gql__customer_email_cohorts`, `shopify_gql__customer_emails`, `shopify_gql__customers`; SQL on warehouse; tables `shopify_gql_customer_tag_data` (shopify_gql_customer_tag_data.csv), `shopify_gql_transaction_data` (shopify_gql_transaction_data.csv), `shopify_gql_discount_application_data` (shopify_gql_discount_application_data.csv), `shopify_gql_customer_data` (shopify_gql_customer_data.csv), `shopify_gql_customer_visit_data` (shopify_gql_customer_visit_data.csv), `shopify_gql_order_tag_data` (shopify_gql_order_tag_data.csv), `shopify_gql_fulfillment_data` (shopify_gql_fulfillment_data.csv), `shopify_gql_metafield_data` (shopify_gql_metafield_data.csv), `shopify_gql_refund_line_item_data` (shopify_gql_refund_line_item_data.csv), `shopify_gql_discount_allocation_data` (shopify_gql_discount_allocation_data.csv), `shopify_gql_order_shipping_line_data` (shopify_gql_order_shipping_line_data.csv), `shopify_gql_order_line_data` (shopify_gql_order_line_data.csv), `shopify_gql_order_data` (shopify_gql_order_data.csv), `shopify_gql_order_line_tax_line_data` (shopify_gql_order_line_tax_line_data.csv), `shopify_gql_order_shipping_tax_line_data` (shopify_gql_order_shipping_tax_line_data.csv), `shopify_gql_refund_data` (shopify_gql_refund_data.csv), `shopify_gql_order_adjustment_data` (shopify_gql_order_adjustment_data.csv), `shopify_gql_customer_address_data` (shopify_gql_customer_address_data.csv), `shopify_gql_abandoned_checkout_data` (shopify_gql_abandoned_checkout_data.csv), `shopify_gql_tender_transaction_data` (shopify_gql_tender_transaction_data.csv), `shopify_gql_order_discount_code_data` (shopify_gql_order_discount_code_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 290 of 291 comparable valid inputs give the same output |
| Needs review | 0 of 17 inputs in review categories () differ |

**What could go wrong:**

- **Numbers change.** If `kind` is 'capture', in `shopify_gql__customer_emails`, `avg_order_value` for 'bea81c1795a612d8fc3a232b156467aa' changes from 99.985 to 199.97.
  - case 303: `precondition-pair` input 'capture' in `shopify_gql_transaction_data.kind` (changed); input shrunk to the rows that show it
  - shopify_gql__customer_emails: row 1, avg_order_value: '99.985' -> '199.97'
  - shopify_gql__customer_emails: row 1, lifetime_total_tax: '13.0' -> '6.5'

Proof ID `ebb0b0b12b4e7498` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/shopify@pr177/out/integration_tests_dbt_project/proof.json`
