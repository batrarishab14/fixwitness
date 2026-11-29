## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `zuora__account_overview`, `account_id` changes from '2c92c0f967640caa0167836a3e396a3b' to empty (and 43 more cells). |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 273 valid inputs.**

For example: If the file is tables as given, in `zuora__account_overview`, `account_id` changes from '2c92c0f967640caa0167836a3e396a3b' to empty (and 43 more cells).

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/zuora@v0.4.0/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `a1d4fbdaa701` (original) vs working tree (fix); changed: `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json` and 11 more. dbt project: changed `int_zuora__account_enriched`; compared `zuora__account_daily_overview`, `zuora__account_overview`, `zuora__line_item_history`, `zuora__monthly_recurring_revenue`, `zuora__subscription_overview`; SQL on warehouse; tables `zuora_invoice_payment_data` (zuora_invoice_payment_data.csv), `zuora_subscription_data` (zuora_subscription_data.csv), `zuora_rate_plan_charge_data` (zuora_rate_plan_charge_data.csv), `zuora_product_rate_plan_data` (zuora_product_rate_plan_data.csv), `zuora_product_rate_plan_charge_data` (zuora_product_rate_plan_charge_data.csv), `zuora_amendment_data` (zuora_amendment_data.csv), `zuora_payment_method_data` (zuora_payment_method_data.csv), `zuora_payment_data` (zuora_payment_data.csv), `zuora_credit_balance_adjustment_data` (zuora_credit_balance_adjustment_data.csv), `zuora_account_data` (zuora_account_data.csv), `zuora_product_data` (zuora_product_data.csv), `zuora_taxation_item_data` (zuora_taxation_item_data.csv), `zuora_invoice_data` (zuora_invoice_data.csv), `zuora_invoice_item_data` (zuora_invoice_item_data.csv), `zuora_contact_data` (zuora_contact_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 35 of 308 comparable valid inputs give the same output |

**What could go wrong:**

- **Values change.** If the file is tables as given, in `zuora__account_overview`, `account_id` changes from '2c92c0f967640caa0167836a3e396a3b' to empty (and 43 more cells).
  - case 000: `file-structure` input '<tables as given>' in `None` (changed)
  - zuora__account_overview: row 1, account_id: '2c92c0f967640caa0167836a3e396a3b' -> ''
  - zuora__account_overview: row 1, account_created_at: '2018-12-06T12:07:17' -> '2016-01-15T16:00:35'
- **Values change.** If `account_id` is 'a; "b"', in `zuora__account_overview`, `account_id` changes from '2c92c0f967640caa0167836a3e396a3b' to empty (and 129 more cells).
  - case 001: `delimiter-mix` input 'a; "b"' in `zuora_invoice_payment_data.account_id` (changed)
  - zuora__account_overview: row 1, account_id: '2c92c0f967640caa0167836a3e396a3b' -> ''
  - zuora__account_overview: row 1, account_created_at: '2018-12-06T12:07:17' -> '2016-01-15T16:00:35'
- **Values change.** If a `zuora_invoice_payment_data` row has an empty `id`, in `zuora__account_overview`, `account_id` changes from 'dff38ac05ae066e479f6ba9b68a23d47' to empty.
  - case 002: `empty` input '' in `zuora_invoice_payment_data.id` (changed); input shrunk to the rows that show it
  - zuora__account_overview: row 1, account_id: '2c92c0f967640caa0167836a3e396a3b' -> ''
  - zuora__account_overview: row 1, account_created_at: '2018-12-06T12:07:17' -> '2016-01-15T16:00:35'
- **Values change.** If `id` repeats the value of another row ('dff38ac0a531a01100012160a3061ef6'), in `zuora__account_overview`, `account_id` changes from 'dff38ac05ae066e479f6ba9b68a23d47' to empty.
  - case 003: `duplicate` input 'dff38ac0a531a01100012160a3061ef6' in `zuora_invoice_payment_data.id` (changed); input shrunk to the rows that show it
  - zuora__account_overview: row 1, account_id: '2c92c0f967640caa0167836a3e396a3b' -> ''
  - zuora__account_overview: row 1, account_created_at: '2018-12-06T12:07:17' -> '2016-01-15T16:00:35'
- **Values change.** If two `zuora_invoice_payment_data` rows of the same group have `id` = 'dff38ac0dfa53a25cf026658c1631e92' and 'DFF38AC0DFA53A25CF026658C1631E92', in `zuora__account_overview`, `account_id` changes from 'dff38ac05ae066e479f6ba9b68a23d47' to empty.
  - case 004: `pairs` input 'dff38ac0dfa53a25cf026658c1631e92 | DFF38AC0DFA53A25CF026658C1631E92' in `zuora_invoice_payment_data.id` (changed); input shrunk to the rows that show it
  - zuora__account_overview: row 1, account_id: '2c92c0f967640caa0167836a3e396a3b' -> ''
  - zuora__account_overview: row 1, account_created_at: '2018-12-06T12:07:17' -> '2016-01-15T16:00:35'
- **Values change.** If a `zuora_invoice_payment_data` row has an empty `account_id`, in `zuora__account_overview`, `account_id` changes from '2c92c0f967640caa0167836a3e396a3b' to empty (and 29 more cells).
  - case 005: `empty` input '' in `zuora_invoice_payment_data.account_id` (changed); input shrunk to the rows that show it
  - zuora__account_overview: row 1, account_id: '2c92c0f967640caa0167836a3e396a3b' -> ''
  - zuora__account_overview: row 1, account_created_at: '2018-12-06T12:07:17' -> '2016-01-15T16:00:35'
- **Values change.** If `account_id` is 'north-east', in `zuora__account_overview`, `account_id` changes from '2c92c0f967640caa0167836a3e396a3b' to empty (and 129 more cells).
  - case 006: `punctuation` input 'north-east' in `zuora_invoice_payment_data.account_id` (changed)
  - zuora__account_overview: row 1, account_id: '2c92c0f967640caa0167836a3e396a3b' -> ''
  - zuora__account_overview: row 1, account_created_at: '2018-12-06T12:07:17' -> '2016-01-15T16:00:35'
- **Values change.** If `account_id` is 'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx…', in `zuora__account_overview`, `account_id` changes from '2c92c0f967640caa0167836a3e396a3b' to empty (and 129 more cells).
  - case 007: `long` input 'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx...' in `zuora_invoice_payment_data.account_id` (changed)
  - zuora__account_overview: row 1, account_id: '2c92c0f967640caa0167836a3e396a3b' -> ''
  - zuora__account_overview: row 1, account_created_at: '2018-12-06T12:07:17' -> '2016-01-15T16:00:35'

Proof ID `59982b5750bb1747` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/zuora@v0.4.0/out/integration_tests_dbt_project/proof.json`
