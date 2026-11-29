## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `zuora__subscription_overview`, the output has 3 rows instead of 3; a new row for '4f3950cb66b9ecc2de9715925dfcac03' appears. |

Not checked: `.gitignore` (not code); `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


`integration_tests`: commit `cf97061d5d73` (original) vs working tree (fix); changed: `.gitignore`, `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/index.html` and 9 more. dbt project: changed `zuora__line_item_history`, `zuora__subscription_overview`; compared `zuora__line_item_history`, `zuora__monthly_recurring_revenue`, `zuora__subscription_overview`; SQL on warehouse; tables `zuora_invoice_payment_data` (zuora_invoice_payment_data.csv), `zuora_subscription_data` (zuora_subscription_data.csv), `zuora_rate_plan_charge_data` (zuora_rate_plan_charge_data.csv), `zuora_product_rate_plan_data` (zuora_product_rate_plan_data.csv), `zuora_product_rate_plan_charge_data` (zuora_product_rate_plan_charge_data.csv), `zuora_amendment_data` (zuora_amendment_data.csv), `zuora_payment_method_data` (zuora_payment_method_data.csv), `zuora_payment_data` (zuora_payment_data.csv), `zuora_credit_balance_adjustment_data` (zuora_credit_balance_adjustment_data.csv), `zuora_account_data` (zuora_account_data.csv), `zuora_product_data` (zuora_product_data.csv), `zuora_taxation_item_data` (zuora_taxation_item_data.csv), `zuora_invoice_data` (zuora_invoice_data.csv), `zuora_invoice_item_data` (zuora_invoice_item_data.csv), `zuora_contact_data` (zuora_contact_data.csv)

| Check | Result |
|---|---|
| Security | not checked (attack payloads turned off) |
| Data unchanged | FAIL: 0 of 308 comparable valid inputs give the same output |

**Why:** the fix changes output on 308 valid inputs.

**What could go wrong:**

- **Rows added or lost.** If the file is tables as given, in `zuora__subscription_overview`, the output has 3 rows instead of 3; a new row for '4f3950cb66b9ecc2de9715925dfcac03' appears.
  - case 000: `file-structure` input '<tables as given>' in `None` (changed)
  - zuora__subscription_overview: row 1, subscription_key: '10c8f32c66f8a5ab46b6ae2a88e457dc' -> '4f3950cb66b9ecc2de9715925dfcac03'
  - zuora__subscription_overview: row 1, subscription_id: '8ad0877b8262bc1e018263418ba12451' -> 'dff38ac0a04b7bdd977a34ba9ce9bb77'
- **Rows added or lost.** If a `zuora_invoice_payment_data` row has an empty `id`, in `zuora__subscription_overview`, the output has 1 row instead of 1; a new row for 'abbf61d1c34fedf7855f7fc029f551b3' appears.
  - case 001: `empty` input '' in `zuora_invoice_payment_data.id` (changed); input shrunk to the rows that show it
  - zuora__line_item_history: row count: 6 -> 7
  - zuora__line_item_history: row 3, tax_amount_home_currency: '12' -> ''
- **Rows added or lost.** If `id` repeats the value of another row ('dff38ac0a531a01100012160a3061ef6'), in `zuora__subscription_overview`, the output has 1 row instead of 1; a new row for 'abbf61d1c34fedf7855f7fc029f551b3' appears.
  - case 002: `duplicate` input 'dff38ac0a531a01100012160a3061ef6' in `zuora_invoice_payment_data.id` (changed); input shrunk to the rows that show it
  - zuora__line_item_history: row count: 6 -> 7
  - zuora__line_item_history: row 3, tax_amount_home_currency: '12' -> ''
- **Rows added or lost.** If two `zuora_invoice_payment_data` rows of the same group have `id` = 'dff38ac0dfa53a25cf026658c1631e92' and 'DFF38AC0DFA53A25CF026658C1631E92', in `zuora__subscription_overview`, the output has 1 row instead of 1; a new row for 'a87fb4708a415eb4ff67c1f3b0f5aac0' appears.
  - case 003: `pairs` input 'dff38ac0dfa53a25cf026658c1631e92 | DFF38AC0DFA53A25CF026658C1631E92' in `zuora_invoice_payment_data.id` (changed); input shrunk to the rows that show it
  - zuora__line_item_history: row count: 6 -> 7
  - zuora__line_item_history: row 3, tax_amount_home_currency: '12' -> ''
- **Rows added or lost.** If a `zuora_invoice_payment_data` row has an empty `account_id`, in `zuora__subscription_overview`, the output has 1 row instead of 1; a new row for 'abbf61d1c34fedf7855f7fc029f551b3' appears.
  - case 004: `empty` input '' in `zuora_invoice_payment_data.account_id` (changed); input shrunk to the rows that show it
  - zuora__line_item_history: row count: 6 -> 7
  - zuora__line_item_history: row 3, tax_amount_home_currency: '12' -> ''
- **Rows added or lost.** If `account_id` repeats the value of another row ('dff38ac075b0b9737438a32e304763fe'), in `zuora__line_item_history`, the output has 7 rows instead of 6; a new row for 'dff38ac0f269f923a189812619f88c6e' appears.
  - case 005: `duplicate` input 'dff38ac075b0b9737438a32e304763fe' in `zuora_invoice_payment_data.account_id` (changed)
  - zuora__line_item_history: row count: 6 -> 7
  - zuora__line_item_history: row 3, tax_amount_home_currency: '12' -> ''
- **Rows added or lost.** If two `zuora_invoice_payment_data` rows of the same group have `account_id` = 'dff38ac0df6edbfb4cb3774f7e21f752' and 'DFF38AC0DF6EDBFB4CB3774F7E21F752', in `zuora__line_item_history`, the output has 7 rows instead of 6; a new row for 'dff38ac0f269f923a189812619f88c6e' appears.
  - case 006: `pairs` input 'dff38ac0df6edbfb4cb3774f7e21f752 | DFF38AC0DF6EDBFB4CB3774F7E21F752' in `zuora_invoice_payment_data.account_id` (changed)
  - zuora__line_item_history: row count: 6 -> 7
  - zuora__line_item_history: row 3, tax_amount_home_currency: '12' -> ''
- **Rows added or lost.** If a `zuora_invoice_payment_data` row has an empty `created_date`, in `zuora__line_item_history`, the output has 7 rows instead of 6; a new row for 'dff38ac0f269f923a189812619f88c6e' appears.
  - case 007: `empty` input '' in `zuora_invoice_payment_data.created_date` (changed)
  - zuora__line_item_history: row count: 6 -> 7
  - zuora__line_item_history: row 3, tax_amount_home_currency: '12' -> ''

Proof ID `9347630e936006bc` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/zuora@v0.2.1/out/integration_tests_dbt_project/proof.json`
