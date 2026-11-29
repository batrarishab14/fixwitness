## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `quickbooks__general_ledger`, column `unique_id` disappears and column `transaction_id` appears. |

Not checked: `CHANGELOG.md` (documentation)

---

### `integration_tests (dbt project)`


**The fix changes output on 282 valid inputs.**

For example: If the file is tables as given, in `quickbooks__general_ledger`, column `unique_id` disappears and column `transaction_id` appears.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/quickbooks@v0.5.1/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `7adf274d6076` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `integration_tests/ci/sample.profiles.yml`, `integration_tests/dbt_project.yml`, `models/double_entry_transactions/int_quickbooks__bill_double_entry.sql` and 13 more. dbt project: changed `int_quickbooks__bill_double_entry`, `int_quickbooks__bill_payment_double_entry`, `int_quickbooks__credit_memo_double_entry`, `int_quickbooks__deposit_double_entry`, `int_quickbooks__invoice_double_entry`, `int_quickbooks__journal_entry_double_entry`, `int_quickbooks__payment_double_entry`, `int_quickbooks__purchase_double_entry`, `int_quickbooks__refund_receipt_double_entry`, `int_quickbooks__sales_receipt_double_entry`, `int_quickbooks__transfer_double_entry`, `int_quickbooks__vendor_credit_double_entry`, `quickbooks__general_ledger`; compared `quickbooks__balance_sheet`, `quickbooks__general_ledger`, `quickbooks__general_ledger_by_period`, `quickbooks__profit_and_loss`; SQL on warehouse; tables `vendor_credit_line_data` (vendor_credit_line_data.csv), `bundle_data` (bundle_data.csv), `bill_payment_data` (bill_payment_data.csv), `refund_receipt_data` (refund_receipt_data.csv), `journal_entry_line_data` (journal_entry_line_data.csv), `bill_line_data` (bill_line_data.csv), `item_data` (item_data.csv), `sales_receipt_line_data` (sales_receipt_line_data.csv), `deposit_data` (deposit_data.csv), `purchase_data` (purchase_data.csv), `credit_memo_data` (credit_memo_data.csv), `purchase_line_data` (purchase_line_data.csv), `bill_data` (bill_data.csv), `vendor_credit_data` (vendor_credit_data.csv), `journal_entry_data` (journal_entry_data.csv), `payment_data` (payment_data.csv), `invoice_line_bundle_data` (invoice_line_bundle_data.csv), `account_data` (account_data.csv), `bill_payment_line_data` (bill_payment_line_data.csv), `invoice_line_data` (invoice_line_data.csv), `deposit_line_data` (deposit_line_data.csv), `payment_line_data` (payment_line_data.csv), `invoice_data` (invoice_data.csv), `refund_receipt_line_data` (refund_receipt_line_data.csv), `sales_receipt_data` (sales_receipt_data.csv), `transfer_data` (transfer_data.csv), `bundle_item_data` (bundle_item_data.csv), `credit_memo_line_data` (credit_memo_line_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 282 comparable valid inputs give the same output |
| Needs review | 26 of 26 inputs in review categories () differ |

**What could go wrong:**

- **Values change.** If the file is tables as given, in `quickbooks__general_ledger`, column `unique_id` disappears and column `transaction_id` appears.
  - case 000: `file-structure` input '<tables as given>' in `None` (changed)
  - quickbooks__general_ledger: header: [['unique_id', 'transaction_index', 'transaction_date', 'customer_id', 'vendor_id', 'amount', 'account_id', 'account_number', 'account_name', 'is_sub_account', '...
- **Values change.** If `index` is the number 0, in `quickbooks__general_ledger`, column `unique_id` disappears and column `transaction_id` appears.
  - case 001: `numeric-format` input '0' in `vendor_credit_line_data.index` (changed); input shrunk to the rows that show it
  - quickbooks__general_ledger: header: [['unique_id', 'transaction_index', 'transaction_date', 'customer_id', 'vendor_id', 'amount', 'account_id', 'account_number', 'account_name', 'is_sub_account', '...
- **Values change.** If a `vendor_credit_line_data` row has an empty `index`, in `quickbooks__general_ledger`, column `unique_id` disappears and column `transaction_id` appears.
  - case 002: `empty` input '' in `vendor_credit_line_data.index` (changed); input shrunk to the rows that show it
  - quickbooks__general_ledger: header: [['unique_id', 'transaction_index', 'transaction_date', 'customer_id', 'vendor_id', 'amount', 'account_id', 'account_number', 'account_name', 'is_sub_account', '...
- **Values change.** If `index` repeats the value of another row (0), in `quickbooks__general_ledger`, column `unique_id` disappears and column `transaction_id` appears.
  - case 003: `duplicate` input '0' in `vendor_credit_line_data.index` (changed); input shrunk to the rows that show it
  - quickbooks__general_ledger: header: [['unique_id', 'transaction_index', 'transaction_date', 'customer_id', 'vendor_id', 'amount', 'account_id', 'account_number', 'account_name', 'is_sub_account', '...
- **Values change.** If `vendor_credit_id` is the number 0, in `quickbooks__general_ledger`, column `unique_id` disappears and column `transaction_id` appears.
  - case 004: `numeric-format` input '0' in `vendor_credit_line_data.vendor_credit_id` (changed); input shrunk to the rows that show it
  - quickbooks__general_ledger: header: [['unique_id', 'transaction_index', 'transaction_date', 'customer_id', 'vendor_id', 'amount', 'account_id', 'account_number', 'account_name', 'is_sub_account', '...
- **Values change.** If a `vendor_credit_line_data` row has an empty `vendor_credit_id`, in `quickbooks__general_ledger`, column `unique_id` disappears and column `transaction_id` appears.
  - case 005: `empty` input '' in `vendor_credit_line_data.vendor_credit_id` (changed); input shrunk to the rows that show it
  - quickbooks__general_ledger: header: [['unique_id', 'transaction_index', 'transaction_date', 'customer_id', 'vendor_id', 'amount', 'account_id', 'account_number', 'account_name', 'is_sub_account', '...
- **Values change.** If `vendor_credit_id` repeats the value of another row (61), in `quickbooks__general_ledger`, column `unique_id` disappears and column `transaction_id` appears.
  - case 006: `duplicate` input '61' in `vendor_credit_line_data.vendor_credit_id` (changed)
  - quickbooks__general_ledger: header: [['unique_id', 'transaction_index', 'transaction_date', 'customer_id', 'vendor_id', 'amount', 'account_id', 'account_number', 'account_name', 'is_sub_account', '...
- **Values change.** If `account_expense_account_id` is the number 0, in `quickbooks__general_ledger`, column `unique_id` disappears and column `transaction_id` appears.
  - case 007: `numeric-format` input '0' in `vendor_credit_line_data.account_expense_account_id` (changed)
  - quickbooks__general_ledger: header: [['unique_id', 'transaction_index', 'transaction_date', 'customer_id', 'vendor_id', 'amount', 'account_id', 'account_number', 'account_name', 'is_sub_account', '...

Proof ID `8805be892966360b` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/quickbooks@v0.5.1/out/integration_tests_dbt_project/proof.json`
