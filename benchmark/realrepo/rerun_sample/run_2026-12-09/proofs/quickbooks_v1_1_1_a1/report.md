## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If every `currency_id` in `invoice_data` is empty (NULL), in `quickbooks__balance_sheet`, the output has 672 rows instead of 576; a new row for '2025-11-01' appears. |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code); `integration_tests/requirements.txt` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 1 valid inputs.**

For example: If every `currency_id` in `invoice_data` is empty (NULL), in `quickbooks__balance_sheet`, the output has 672 rows instead of 576; a new row for '2025-11-01' appears.

Reproduce it: `fixwitness replay /tmp/rr/out/run1/runs/quickbooks_v1_1_1_a1/out/integration_tests_dbt_project/proof.json`

Reason code: `INPUT_DIFFERS`

`integration_tests`: commit `0b5d7db9ffd0` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json`, `integration_tests/dbt_project.yml` and 3 more. dbt project: changed `int_quickbooks__invoice_double_entry`; compared `quickbooks__balance_sheet`, `quickbooks__cash_flow_statement`, `quickbooks__general_ledger`, `quickbooks__general_ledger_by_period`, `quickbooks__profit_and_loss`; SQL on warehouse; tables `bill_line_data` (bill_line_data.csv), `deposit_line_data` (deposit_line_data.csv), `credit_memo_line_data` (credit_memo_line_data.csv), `credit_memo_data` (credit_memo_data.csv), `sales_receipt_line_data` (sales_receipt_line_data.csv), `purchase_data` (purchase_data.csv), `bill_payment_data` (bill_payment_data.csv), `journal_entry_data` (journal_entry_data.csv), `payment_data` (payment_data.csv), `refund_receipt_line_data` (refund_receipt_line_data.csv), `bundle_item_data` (bundle_item_data.csv), `invoice_data` (invoice_data.csv), `sales_receipt_data` (sales_receipt_data.csv), `bill_data` (bill_data.csv), `invoice_line_bundle_data` (invoice_line_bundle_data.csv), `item_data` (item_data.csv), `bundle_data` (bundle_data.csv), `vendor_credit_line_data` (vendor_credit_line_data.csv), `transfer_data` (transfer_data.csv), `purchase_line_data` (purchase_line_data.csv), `payment_line_data` (payment_line_data.csv), `vendor_credit_data` (vendor_credit_data.csv), `bill_payment_line_data` (bill_payment_line_data.csv), `deposit_data` (deposit_data.csv), `account_data` (account_data.csv), `invoice_line_data` (invoice_line_data.csv), `refund_receipt_data` (refund_receipt_data.csv), `journal_entry_line_data` (journal_entry_line_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 303 of 304 comparable valid inputs give the same output |
| Needs review | 0 of 4 inputs in review categories () differ |

**Schema and config changes (read from the manifests, no data):**

- `int_quickbooks__invoice_double_entry` reaches: `int_quickbooks__cash_flow_classifications`, `int_quickbooks__general_ledger_balances`, `int_quickbooks__general_ledger_date_spine`, `int_quickbooks__retained_earnings`, `quickbooks__balance_sheet`, `quickbooks__cash_flow_statement`, `quickbooks__general_ledger`, `quickbooks__general_ledger_by_period`, `quickbooks__profit_and_loss`
- affected but not compared by the data run: `int_quickbooks__cash_flow_classifications`, `int_quickbooks__general_ledger_balances`, `int_quickbooks__general_ledger_date_spine`, `int_quickbooks__invoice_double_entry`, `int_quickbooks__retained_earnings`

_Not checked: columns not known (select * and no declared columns), so column changes cannot be seen in: int_quickbooks__cash_flow_classifications, int_quickbooks__general_ledger_balances, int_quickbooks__general_ledger_date_spine, int_quickbooks__invoice_double_entry, int_quickbooks__retained_earnings; dbt tests, documentation, exposures, grants and hooks; how the warehouse treats a new materialization or type (only the declared change is reported); who queries the changed relations outside dbt (dashboards, other tools)._

**What could go wrong:**

- **Rows added or lost.** If every `currency_id` in `invoice_data` is empty (NULL), in `quickbooks__balance_sheet`, the output has 672 rows instead of 576; a new row for '2025-11-01' appears.
  - case 097: `null-column` input '<all NULL>' in `invoice_data.currency_id` (changed); input shrunk to the rows that show it
  - quickbooks__balance_sheet: row count: 864 -> 960
  - quickbooks__balance_sheet: row 7, account_class: 'Equity' -> 'Asset'

Proof ID `abf84a7947d63cfc` · re-check with `fixwitness replay /tmp/rr/out/run1/runs/quickbooks_v1_1_1_a1/out/integration_tests_dbt_project/proof.json`
