## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If `amount` repeats the value of another row (21), in `stripe__line_item_enhanced`, `line_item_index` changes from 2 to 1 (and 1 more cell). |

---

### `integration_tests (dbt project)`


**The fix changes output on 3 valid inputs.**

For example: If `amount` repeats the value of another row (21), in `stripe__line_item_enhanced`, `line_item_index` changes from 2 to 1 (and 1 more cell).

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/stripe@pr162/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `42687a212832` (original) vs working tree (fix); changed: `models/standardized_models/stripe__line_item_enhanced.sql`, `models/stripe__subscription_item_mrr_report.sql`. dbt project: changed `stripe__line_item_enhanced`, `stripe__subscription_item_mrr_report`; compared `stripe__line_item_enhanced`, `stripe__subscription_item_mrr_report`; SQL on warehouse; tables `fee_data` (fee_data.csv), `account_data` (account_data.csv), `balance_transaction_data` (balance_transaction_data.csv), `price_data` (price_data.csv), `customer_data` (customer_data.csv), `subscription_item_data` (subscription_item_data.csv), `payment_intent_data` (payment_intent_data.csv), `refund_data` (refund_data.csv), `payment_method_data` (payment_method_data.csv), `invoice_data` (invoice_data.csv), `subscription_discount_data_postgres` (subscription_discount_data_postgres.csv), `product_data` (product_data.csv), `discount_data_postgres` (discount_data_postgres.csv), `charge_data` (charge_data.csv), `subscription_history_data` (subscription_history_data.csv), `coupon_data` (coupon_data.csv), `invoice_line_item_data` (invoice_line_item_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 298 of 301 comparable valid inputs give the same output |
| Needs review | 0 of 7 inputs in review categories () differ |

**What could go wrong:**

- **Numbers change.** If `amount` repeats the value of another row (21), in `stripe__line_item_enhanced`, `line_item_index` changes from 2 to 1 (and 1 more cell).
  - case 279: `duplicate` input '21' in `invoice_line_item_data.amount` (changed); input shrunk to the rows that show it
  - stripe__line_item_enhanced: row 2, line_item_index: '2' -> '1'
  - stripe__line_item_enhanced: row 3, line_item_index: '1' -> '2'
  - the same change on 1 more input(s): case 294 (all NULL)
- **Values change.** If two `invoice_line_item_data` rows of the same group have `currency` = 'usd' and 'USD', in `stripe__line_item_enhanced`, `currency` changes from 'USD' to 'usd' (and 1 more cell).
  - case 282: `pairs` input 'usd | USD' in `invoice_line_item_data.currency` (changed); input shrunk to the rows that show it
  - stripe__line_item_enhanced: row 3, currency: 'USD' -> 'usd'
  - stripe__line_item_enhanced: row 4, currency: 'usd' -> 'USD'

Proof ID `3a85d49e57b63602` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/stripe@pr162/out/integration_tests_dbt_project/proof.json`
