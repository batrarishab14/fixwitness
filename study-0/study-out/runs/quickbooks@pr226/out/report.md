## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `quickbooks__cash_flow_statement`, `cash_converted_ending_period` changes from -150.0 to 150.0 (and 21 more cells). |

Not checked: `DECISIONLOG.md` (documentation); `models/docs.md` (documentation)

---

### `integration_tests (dbt project)`


**The fix changes output on 264 valid inputs.**

For example: If the file is tables as given, in `quickbooks__cash_flow_statement`, `cash_converted_ending_period` changes from -150.0 to 150.0 (and 21 more cells).

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/quickbooks@pr226/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `28d88f6863e2` (original) vs working tree (fix); changed: `DECISIONLOG.md`, `integration_tests/tests/integrity/cash_flow_amounts_match.sql`, `integration_tests/tests/integrity/cash_flow_non_cash_asset_signs.sql`, `models/docs.md`, `models/intermediate/int_quickbooks__cash_flow_classifications.sql`. dbt project: changed `quickbooks__cash_flow_statement`; compared `quickbooks__cash_flow_statement`; SQL on warehouse; tables `bill_payment_data` (bill_payment_data.csv), `credit_memo_line_data` (credit_memo_line_data.csv), `account_data` (account_data.csv), `vendor_credit_data` (vendor_credit_data.csv), `sales_receipt_line_data` (sales_receipt_line_data.csv), `deposit_data` (deposit_data.csv), `payment_data` (payment_data.csv), `payment_line_data` (payment_line_data.csv), `refund_receipt_data` (refund_receipt_data.csv), `bill_data` (bill_data.csv), `invoice_line_bundle_data` (invoice_line_bundle_data.csv), `invoice_line_data` (invoice_line_data.csv), `bundle_item_data` (bundle_item_data.csv), `purchase_line_data` (purchase_line_data.csv), `deposit_line_data` (deposit_line_data.csv), `invoice_data` (invoice_data.csv), `bill_payment_line_data` (bill_payment_line_data.csv), `refund_receipt_line_data` (refund_receipt_line_data.csv), `journal_entry_line_data` (journal_entry_line_data.csv), `bill_line_data` (bill_line_data.csv), `purchase_data` (purchase_data.csv), `bundle_data` (bundle_data.csv), `sales_receipt_data` (sales_receipt_data.csv), `journal_entry_data` (journal_entry_data.csv), `credit_memo_data` (credit_memo_data.csv), `item_data` (item_data.csv), `vendor_credit_line_data` (vendor_credit_line_data.csv), `transfer_data` (transfer_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 40 of 304 comparable valid inputs give the same output |
| Needs review | 4 of 4 inputs in review categories () differ |

**What could go wrong:**

- **Numbers change.** If the file is tables as given, in `quickbooks__cash_flow_statement`, `cash_converted_ending_period` changes from -150.0 to 150.0 (and 21 more cells).
  - case 000: `file-structure` input '<tables as given>' (changed)
  - quickbooks__cash_flow_statement: row 41, cash_converted_ending_period: '-150.0' -> '150.0'
  - quickbooks__cash_flow_statement: row 41, cash_converted_net_period: '-150.0' -> '150.0'
  - the same change on 6 more input(s): case 002 (no detail), case 003 (23), case 004 (0), case 005 (no detail), case 006 (28), ...
- **Numbers change.** If `id` is the number 0, in `quickbooks__cash_flow_statement`, `cash_ending_period` changes from -1500.0 to 1500.0 (and 87 more cells).
  - case 001: `numeric-format` input '0' in `bill_payment_data.id` (changed); input shrunk to the rows that show it
  - quickbooks__cash_flow_statement: row 37, cash_converted_ending_period: '-150.0' -> '150.0'
  - quickbooks__cash_flow_statement: row 37, cash_converted_net_period: '-150.0' -> '150.0'

Proof ID `12ecc63641cd98f0` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/quickbooks@pr226/out/integration_tests_dbt_project/proof.json`
