## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `quickbooks__balance_sheet`, `converted_amount` changes from -349998 to -255762 (and 145 more cells). |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


`integration_tests`: commit `dfc8f6836105` (original) vs working tree (fix); changed: `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json` and 2 more. dbt project: changed `int_quickbooks__bill_payment_double_entry`; compared `quickbooks__balance_sheet`, `quickbooks__cash_flow_statement`, `quickbooks__general_ledger`, `quickbooks__general_ledger_by_period`, `quickbooks__profit_and_loss`; SQL on warehouse; tables `vendor_credit_line_data` (vendor_credit_line_data.csv), `bundle_data` (bundle_data.csv), `bill_payment_data` (bill_payment_data.csv), `refund_receipt_data` (refund_receipt_data.csv), `journal_entry_line_data` (journal_entry_line_data.csv), `bill_line_data` (bill_line_data.csv), `item_data` (item_data.csv), `sales_receipt_line_data` (sales_receipt_line_data.csv), `deposit_data` (deposit_data.csv), `purchase_data` (purchase_data.csv), `credit_memo_data` (credit_memo_data.csv), `purchase_line_data` (purchase_line_data.csv), `bill_data` (bill_data.csv), `vendor_credit_data` (vendor_credit_data.csv), `journal_entry_data` (journal_entry_data.csv), `payment_data` (payment_data.csv), `invoice_line_bundle_data` (invoice_line_bundle_data.csv), `account_data` (account_data.csv), `bill_payment_line_data` (bill_payment_line_data.csv), `invoice_line_data` (invoice_line_data.csv), `deposit_line_data` (deposit_line_data.csv), `payment_line_data` (payment_line_data.csv), `invoice_data` (invoice_data.csv), `refund_receipt_line_data` (refund_receipt_line_data.csv), `sales_receipt_data` (sales_receipt_data.csv), `transfer_data` (transfer_data.csv), `bundle_item_data` (bundle_item_data.csv), `bill_linked_txn_data` (bill_linked_txn_data.csv), `credit_memo_line_data` (credit_memo_line_data.csv)

| Check | Result |
|---|---|
| Security | not checked (attack payloads turned off) |
| Data unchanged | FAIL: 73 of 300 comparable valid inputs give the same output |
| Needs review | 6 of 8 inputs in review categories () differ |

**Why:** the fix changes output on 227 valid inputs.

**What could go wrong:**

- **Numbers change.** If the file is tables as given, in `quickbooks__balance_sheet`, `converted_amount` changes from -349998 to -255762 (and 145 more cells).
  - case 000: `file-structure` input '<tables as given>' in `None` (changed)
  - quickbooks__balance_sheet: row 183, converted_amount: '-349998' -> '-255762'
  - quickbooks__balance_sheet: row 184, converted_amount: '-349998' -> '-255762'
- **Numbers change.** If `amount` is the number 0, in `quickbooks__general_ledger`, `adjusted_converted_amount` for '42e7b4237887f083b6ce1640f87390f9' changes from -34563 to -10000 (and 5 more cells).
  - case 001: `numeric-format` input '0' in `vendor_credit_line_data.amount` (changed); input shrunk to the rows that show it
  - quickbooks__balance_sheet: row 183, converted_amount: '-349998' -> '-255762'
  - quickbooks__balance_sheet: row 184, converted_amount: '-349998' -> '-255762'
- **Numbers change.** If a `vendor_credit_line_data` row has an empty `amount`, in `quickbooks__general_ledger`, `running_converted_balance` for '26d45571f7857aabbe4872248eb32220' changes from -237589 to -213026 (and 18 more cells).
  - case 002: `empty` input '' in `vendor_credit_line_data.amount` (changed); input shrunk to the rows that show it
  - quickbooks__balance_sheet: row 183, converted_amount: '-349998' -> '-255762'
  - quickbooks__balance_sheet: row 184, converted_amount: '-349998' -> '-255762'
- **Numbers change.** If `amount` repeats the value of another row (800), in `quickbooks__balance_sheet`, `converted_amount` changes from -349998 to -255762 (and 145 more cells).
  - case 003: `duplicate` input '800' in `vendor_credit_line_data.amount` (changed)
  - quickbooks__balance_sheet: row 183, converted_amount: '-349998' -> '-255762'
  - quickbooks__balance_sheet: row 184, converted_amount: '-349998' -> '-255762'
- **Numbers change.** If every `amount` in `vendor_credit_line_data` is empty (NULL), in `quickbooks__balance_sheet`, `converted_amount` changes from -349998 to -255762 (and 145 more cells).
  - case 004: `null-column` input '<all NULL>' in `vendor_credit_line_data.amount` (changed)
  - quickbooks__balance_sheet: row 183, converted_amount: '-349998' -> '-255762'
  - quickbooks__balance_sheet: row 184, converted_amount: '-349998' -> '-255762'
- **Numbers change.** If a `refund_receipt_data` row has an empty `exchange_rate`, in `quickbooks__balance_sheet`, `converted_amount` changes from -349998 to -255762 (and 145 more cells).
  - case 055: `empty` input '' in `refund_receipt_data.exchange_rate` (changed)
  - quickbooks__balance_sheet: row 183, converted_amount: '-349998' -> '-255762'
  - quickbooks__balance_sheet: row 184, converted_amount: '-349998' -> '-255762'
- **Numbers change.** If `exchange_rate` repeats the value of another row (''), in `quickbooks__balance_sheet`, `converted_amount` changes from -349998 to -255762 (and 145 more cells).
  - case 056: `duplicate` input '' in `refund_receipt_data.exchange_rate` (changed)
  - quickbooks__balance_sheet: row 183, converted_amount: '-349998' -> '-255762'
  - quickbooks__balance_sheet: row 184, converted_amount: '-349998' -> '-255762'
- **Numbers change.** If a `refund_receipt_data` row has an empty `total_amount`, in `quickbooks__balance_sheet`, `converted_amount` changes from -349998 to -255762 (and 145 more cells).
  - case 057: `empty` input '' in `refund_receipt_data.total_amount` (changed)
  - quickbooks__balance_sheet: row 183, converted_amount: '-349998' -> '-255762'
  - quickbooks__balance_sheet: row 184, converted_amount: '-349998' -> '-255762'

Proof ID `1e99a7d61e889387` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/quickbooks@v0.19.0/out/integration_tests_dbt_project/proof.json`
