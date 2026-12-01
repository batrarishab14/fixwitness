## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If an `invoice_data` row has an empty `currency_id`, in `quickbooks__balance_sheet`, the output has 192 rows instead of 96; a new row for '2023-01-01' appears. |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code); `integration_tests/requirements.txt` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 2 valid inputs.**

For example: If an `invoice_data` row has an empty `currency_id`, in `quickbooks__balance_sheet`, the output has 192 rows instead of 96; a new row for '2023-01-01' appears.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/quickbooks@v1.2.1/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `74ba053a2c70` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json`, `integration_tests/dbt_project.yml` and 3 more. dbt project: changed `int_quickbooks__invoice_double_entry`; compared `quickbooks__balance_sheet`, `quickbooks__cash_flow_statement`, `quickbooks__general_ledger`, `quickbooks__general_ledger_by_period`, `quickbooks__profit_and_loss`; SQL on warehouse; tables `bill_payment_data` (bill_payment_data.csv), `credit_memo_line_data` (credit_memo_line_data.csv), `account_data` (account_data.csv), `vendor_credit_data` (vendor_credit_data.csv), `sales_receipt_line_data` (sales_receipt_line_data.csv), `deposit_data` (deposit_data.csv), `payment_data` (payment_data.csv), `payment_line_data` (payment_line_data.csv), `refund_receipt_data` (refund_receipt_data.csv), `bill_data` (bill_data.csv), `invoice_line_bundle_data` (invoice_line_bundle_data.csv), `invoice_line_data` (invoice_line_data.csv), `bundle_item_data` (bundle_item_data.csv), `purchase_line_data` (purchase_line_data.csv), `deposit_line_data` (deposit_line_data.csv), `invoice_data` (invoice_data.csv), `bill_payment_line_data` (bill_payment_line_data.csv), `refund_receipt_line_data` (refund_receipt_line_data.csv), `journal_entry_line_data` (journal_entry_line_data.csv), `bill_line_data` (bill_line_data.csv), `purchase_data` (purchase_data.csv), `bundle_data` (bundle_data.csv), `sales_receipt_data` (sales_receipt_data.csv), `journal_entry_data` (journal_entry_data.csv), `credit_memo_data` (credit_memo_data.csv), `item_data` (item_data.csv), `vendor_credit_line_data` (vendor_credit_line_data.csv), `transfer_data` (transfer_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 300 of 302 comparable valid inputs give the same output |
| Needs review | 0 of 6 inputs in review categories () differ |

**What could go wrong:**

- **Rows added or lost.** If an `invoice_data` row has an empty `currency_id`, in `quickbooks__balance_sheet`, the output has 192 rows instead of 96; a new row for '2023-01-01' appears.
  - case 195: `empty` input '' in `invoice_data.currency_id` (changed); input shrunk to the rows that show it
  - quickbooks__balance_sheet: row count: 864 -> 960
  - quickbooks__balance_sheet: row 7, account_class: 'Equity' -> 'Asset'
- **Rows added or lost.** If every `currency_id` in `invoice_data` is empty (NULL), in `quickbooks__balance_sheet`, the output has 960 rows instead of 864; a new row for '2026-03-01' appears.
  - case 224: `null-column` input '<all NULL>' in `invoice_data.currency_id` (changed)
  - quickbooks__balance_sheet: row count: 864 -> 960
  - quickbooks__balance_sheet: row 7, account_class: 'Equity' -> 'Asset'

Proof ID `6f9193d449110fa3` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/quickbooks@v1.2.1/out/integration_tests_dbt_project/proof.json`
