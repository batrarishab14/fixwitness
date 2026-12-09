## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | INCONCLUSIVE | not exercisable with this data: no input reaches what the change touched ('forever', 'once', 'repeating'), so identical output proves nothing about it; add rows that have it |

Not checked: `CHANGELOG.md` (documentation); `DECISIONLOG.md` (documentation); `README.md` (documentation); `analyses/README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**Not exercisable with this data: no input reaches what the change touched ('forever', 'once', 'repeating'), so identical output proves nothing about it; add rows that have it.**

Reason code: `NOT_EXERCISABLE`

Coverage: not exercisable with this data: no input reaches what the change touched ('forever', 'once', 'repeating'), so identical output proves nothing about it; add rows that have it

`integration_tests`: commit `9706662ee04f` (original) vs working tree (fix); changed: `.quickstart/quickstart.yml`, `CHANGELOG.md`, `DECISIONLOG.md`, `README.md`, `analyses/README.md` and 17 more. dbt project: changed `stg_stripe__coupon`, `stg_stripe__coupon_tmp`, `stg_stripe__price_plan`, `stg_stripe__subscription_item`, `stripe__subscription_item_mrr_report`; compared `stripe__invoice_details`, `stripe__invoice_line_item_details`, `stripe__line_item_enhanced`, `stripe__subscription_details`; SQL on warehouse; tables `payment_method_data` (payment_method_data.csv), `price_data` (price_data.csv), `discount_data_postgres` (discount_data_postgres.csv), `invoice_data` (invoice_data.csv), `subscription_item_data` (subscription_item_data.csv), `balance_transaction_data` (balance_transaction_data.csv), `invoice_line_item_data` (invoice_line_item_data.csv), `fee_data` (fee_data.csv), `customer_data` (customer_data.csv), `subscription_history_data` (subscription_history_data.csv), `refund_data` (refund_data.csv), `payment_intent_data` (payment_intent_data.csv), `product_data` (product_data.csv), `account_data` (account_data.csv), `charge_data` (charge_data.csv)

| Check | Result |
|---|---|
| Data unchanged | PASS: 304 of 304 comparable valid inputs give the same output |
| Needs review | 0 of 4 inputs in review categories () differ |

**Schema and config changes (read from the manifests, no data):**

- [info] `int_stripe__subscription_discount`: model added - new model
- [info] `stg_stripe__coupon`: model added - new model
- [info] `stg_stripe__coupon_tmp`: model added - new model
- [info] `stripe__subscription_item_mrr_report`: model added - new model
- `int_stripe__subscription_discount` reaches: `stripe__subscription_item_mrr_report`
- `stg_stripe__coupon` reaches: `int_stripe__subscription_discount`, `stripe__subscription_item_mrr_report`
- `stg_stripe__coupon_tmp` reaches: `int_stripe__subscription_discount`, `stg_stripe__coupon`, `stripe__subscription_item_mrr_report`
- `stg_stripe__price_plan` reaches: `stripe__invoice_details`, `stripe__invoice_line_item_details`, `stripe__line_item_enhanced`, `stripe__subscription_item_mrr_report`
- `stg_stripe__subscription_item` reaches: `int_stripe__deduped_subscription_item`, `stripe__line_item_enhanced`, `stripe__subscription_details`, `stripe__subscription_item_mrr_report`
- affected but not compared by the data run: `int_stripe__deduped_subscription_item`, `int_stripe__subscription_discount`, `stg_stripe__coupon`, `stg_stripe__price_plan`, `stg_stripe__subscription_item`, `stripe__subscription_item_mrr_report`

_Not checked: columns not known (select * and no declared columns), so column changes cannot be seen in: int_stripe__deduped_subscription_item, int_stripe__subscription_discount, stg_stripe__coupon_tmp; dbt tests, documentation, exposures, grants and hooks; how the warehouse treats a new materialization or type (only the declared change is reported); who queries the changed relations outside dbt (dashboards, other tools)._

Proof ID `c636ef83303830de` · re-check with `fixwitness replay /tmp/rr/out/run1/runs/stripe_v1_3_0_a2/out/integration_tests_dbt_project/proof.json`
