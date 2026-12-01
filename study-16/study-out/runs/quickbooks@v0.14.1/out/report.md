## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If `total_amount` is the number 0, the fix fails (fixwitness.sqlrun: query failed: DivisionByZero: division by zero) while the original runs. |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 1 valid inputs.**

For example: If `total_amount` is the number 0, the fix fails (fixwitness.sqlrun: query failed: DivisionByZero: division by zero) while the original runs.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/quickbooks@v0.14.1/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `d09c84384a11` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json`, `docs/run_results.json` and 7 more. dbt project: changed `int_quickbooks__deposit_double_entry`, `int_quickbooks__deposit_transactions`; compared `quickbooks__balance_sheet`, `quickbooks__cash_flow_statement`, `quickbooks__expenses_sales_enhanced`, `quickbooks__general_ledger`, `quickbooks__general_ledger_by_period`, `quickbooks__profit_and_loss`; SQL on warehouse; tables `bill_payment_data` (bill_payment_data.csv), `credit_memo_line_data` (credit_memo_line_data.csv), `account_data` (account_data.csv), `vendor_credit_data` (vendor_credit_data.csv), `sales_receipt_line_data` (sales_receipt_line_data.csv), `deposit_data` (deposit_data.csv), `payment_data` (payment_data.csv), `customer_data` (customer_data.csv), `payment_line_data` (payment_line_data.csv), `department_data` (department_data.csv), `refund_receipt_data` (refund_receipt_data.csv), `bill_data` (bill_data.csv), `invoice_line_bundle_data` (invoice_line_bundle_data.csv), `invoice_line_data` (invoice_line_data.csv), `bundle_item_data` (bundle_item_data.csv), `purchase_line_data` (purchase_line_data.csv), `deposit_line_data` (deposit_line_data.csv), `invoice_data` (invoice_data.csv), `bill_payment_line_data` (bill_payment_line_data.csv), `refund_receipt_line_data` (refund_receipt_line_data.csv), `journal_entry_line_data` (journal_entry_line_data.csv), `vendor_data` (vendor_data.csv), `bill_line_data` (bill_line_data.csv), `purchase_data` (purchase_data.csv), `bundle_data` (bundle_data.csv), `sales_receipt_data` (sales_receipt_data.csv), `journal_entry_data` (journal_entry_data.csv), `credit_memo_data` (credit_memo_data.csv), `item_data` (item_data.csv), `vendor_credit_line_data` (vendor_credit_line_data.csv), `transfer_data` (transfer_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 301 of 302 comparable valid inputs give the same output |
| Not comparable | 2 valid inputs made the original fail too |
| Needs review | 0 of 4 inputs in review categories () differ |

- Note: 2 valid inputs could not be compared because the original failed on them

**What could go wrong:**

- **The job fails.** If `total_amount` is the number 0, the fix fails (fixwitness.sqlrun: query failed: DivisionByZero: division by zero) while the original runs.
  - case 107: `numeric-format` input '0' in `deposit_data.total_amount` (after-failed); input shrunk to the rows that show it
  - the fix failed where the original worked: fixwitness.sqlrun: query failed: DivisionByZero: division by zero

Proof ID `9870db2a2d372021` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/quickbooks@v0.14.1/out/integration_tests_dbt_project/proof.json`
