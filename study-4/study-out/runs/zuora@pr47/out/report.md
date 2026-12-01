## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `zuora__account_overview`, `is_currently_subscribed` changes from 'true' to 'false' (and 10 more cells). |

---

### `integration_tests (dbt project)`


**The fix changes output on 308 valid inputs.**

For example: If the file is tables as given, in `zuora__account_overview`, `is_currently_subscribed` changes from 'true' to 'false' (and 10 more cells).

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/zuora@pr47/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `dd3bbc7774f4` (original) vs working tree (fix); changed: `models/intermediate/int_zuora__account_enriched.sql`. dbt project: changed `int_zuora__account_enriched`; compared `zuora__account_daily_overview`, `zuora__account_overview`, `zuora__line_item_history`, `zuora__monthly_recurring_revenue`, `zuora__subscription_overview`; SQL on warehouse; tables `zuora_taxation_item_data` (zuora_taxation_item_data.csv), `zuora_credit_balance_adjustment_data` (zuora_credit_balance_adjustment_data.csv), `zuora_subscription_data` (zuora_subscription_data.csv), `zuora_product_rate_plan_data` (zuora_product_rate_plan_data.csv), `zuora_invoice_data` (zuora_invoice_data.csv), `zuora_payment_method_data` (zuora_payment_method_data.csv), `zuora_amendment_data` (zuora_amendment_data.csv), `zuora_invoice_payment_data` (zuora_invoice_payment_data.csv), `zuora_rate_plan_charge_data` (zuora_rate_plan_charge_data.csv), `zuora_payment_data` (zuora_payment_data.csv), `zuora_invoice_item_data` (zuora_invoice_item_data.csv), `zuora_contact_data` (zuora_contact_data.csv), `zuora_product_rate_plan_charge_data` (zuora_product_rate_plan_charge_data.csv), `zuora_account_data` (zuora_account_data.csv), `zuora_product_data` (zuora_product_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 308 comparable valid inputs give the same output |

**What could go wrong:**

- **Values change.** If the file is tables as given, in `zuora__account_overview`, `is_currently_subscribed` changes from 'true' to 'false' (and 10 more cells).
  - case 000: `file-structure` input '<tables as given>' (changed)
  - zuora__account_overview: row 1, is_currently_subscribed: 'true' -> 'false'
  - zuora__account_overview: row 2, is_currently_subscribed: 'true' -> 'false'
- **Values change.** If `account_id` is 'a; "b"', in `zuora__account_overview`, `is_currently_subscribed` changes from 'true' to 'false' (and 6 more cells).
  - case 001: `delimiter-mix` input 'a; "b"' in `zuora_taxation_item_data.account_id` (changed)
  - zuora__account_overview: row 1, is_currently_subscribed: 'true' -> 'false'
  - zuora__account_overview: row 3, first_charge_processed_at: '' -> '2016-01-15T23:23:00'
  - the same change on 4 more input(s): case 004 (dff38ac03b24a6efd976ad1221ebd5cc / DF...), case 005 (no detail), case 006 (north-east), case 007 (xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx...)
- **Values change.** If a `zuora_taxation_item_data` row has an empty `id`, in `zuora__account_overview`, `is_currently_subscribed` for 'test.fw_compiled' changes from 'true' to 'false'.
  - case 002: `empty` input '' in `zuora_taxation_item_data.id` (changed); input shrunk to the rows that show it
  - zuora__account_overview: row 1, is_currently_subscribed: 'true' -> 'false'
  - zuora__account_overview: row 3, first_charge_processed_at: '' -> '2016-01-15T23:23:00'
  - the same change on 1 more input(s): case 003 (dff38ac095012f19007b8a0942416110)

Proof ID `c9e128f13558c121` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/zuora@pr47/out/integration_tests_dbt_project/proof.json`
