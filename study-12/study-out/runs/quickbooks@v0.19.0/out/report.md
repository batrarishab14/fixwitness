## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `quickbooks__balance_sheet`, `converted_amount` changes from -349998 to -255762 (and 145 more cells). |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


`integration_tests`: commit `dfc8f6836105` (original) vs working tree (fix); changed: `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json` and 2 more. dbt project: changed `int_quickbooks__bill_payment_double_entry`; compared `quickbooks__balance_sheet`, `quickbooks__cash_flow_statement`, `quickbooks__general_ledger`, `quickbooks__general_ledger_by_period`, `quickbooks__profit_and_loss`; SQL on warehouse; tables `bill_payment_data` (bill_payment_data.csv), `credit_memo_line_data` (credit_memo_line_data.csv), `account_data` (account_data.csv), `vendor_credit_data` (vendor_credit_data.csv), `bill_linked_txn_data` (bill_linked_txn_data.csv), `sales_receipt_line_data` (sales_receipt_line_data.csv), `deposit_data` (deposit_data.csv), `payment_data` (payment_data.csv), `payment_line_data` (payment_line_data.csv), `refund_receipt_data` (refund_receipt_data.csv), `bill_data` (bill_data.csv), `invoice_line_bundle_data` (invoice_line_bundle_data.csv), `invoice_line_data` (invoice_line_data.csv), `bundle_item_data` (bundle_item_data.csv), `purchase_line_data` (purchase_line_data.csv), `deposit_line_data` (deposit_line_data.csv), `invoice_data` (invoice_data.csv), `bill_payment_line_data` (bill_payment_line_data.csv), `refund_receipt_line_data` (refund_receipt_line_data.csv), `journal_entry_line_data` (journal_entry_line_data.csv), `bill_line_data` (bill_line_data.csv), `purchase_data` (purchase_data.csv), `bundle_data` (bundle_data.csv), `sales_receipt_data` (sales_receipt_data.csv), `journal_entry_data` (journal_entry_data.csv), `credit_memo_data` (credit_memo_data.csv), `item_data` (item_data.csv), `vendor_credit_line_data` (vendor_credit_line_data.csv), `transfer_data` (transfer_data.csv)

| Check | Result |
|---|---|
| Security | not checked (attack payloads turned off) |
| Data unchanged | FAIL: 123 of 596 comparable valid inputs give the same output |
| Not comparable | 2 valid inputs made the original fail too |
| Needs review | 8 of 10 inputs in review categories () differ |

**Why:** the fix changes output on 473 valid inputs.

- Note: 2 valid inputs could not be compared because the original failed on them

**What could go wrong:**

- **Numbers change.** If the file is tables as given, in `quickbooks__balance_sheet`, `converted_amount` changes from -349998 to -255762 (and 145 more cells).
  - case 000: `file-structure` input '<tables as given>' in `None` (changed)
  - quickbooks__balance_sheet: row 183, converted_amount: '-349998' -> '-255762'
  - quickbooks__balance_sheet: row 184, converted_amount: '-349998' -> '-255762'
- **Numbers change.** If `credit_memo_id` is the number 0, in `quickbooks__general_ledger`, `adjusted_converted_amount` for '719ecd73cc8df8f1671421eec0b2d0c0' changes from -96136 to -50000 (and 3 more cells).
  - case 094: `numeric-format` input '0' in `credit_memo_line_data.credit_memo_id` (changed); input shrunk to the rows that show it
  - quickbooks__balance_sheet: row 183, converted_amount: '-349998' -> '-255762'
  - quickbooks__balance_sheet: row 184, converted_amount: '-349998' -> '-255762'
- **Numbers change.** If `credit_memo_id` repeats the value of another row (32527), in `quickbooks__balance_sheet`, `converted_amount` changes from -349998 to -255762 (and 145 more cells).
  - case 096: `duplicate` input '32527' in `credit_memo_line_data.credit_memo_id` (changed)
  - quickbooks__balance_sheet: row 183, converted_amount: '-349998' -> '-255762'
  - quickbooks__balance_sheet: row 184, converted_amount: '-349998' -> '-255762'
- **Numbers change.** If `index` is the number 0, in `quickbooks__balance_sheet`, `converted_amount` changes from -349998 to -255762 (and 145 more cells).
  - case 097: `numeric-format` input '0' in `credit_memo_line_data.index` (changed)
  - quickbooks__balance_sheet: row 183, converted_amount: '-349998' -> '-255762'
  - quickbooks__balance_sheet: row 184, converted_amount: '-349998' -> '-255762'
- **Numbers change.** If a `credit_memo_line_data` row has an empty `index`, in `quickbooks__balance_sheet`, `converted_amount` changes from -349998 to -255762 (and 145 more cells).
  - case 098: `empty` input '' in `credit_memo_line_data.index` (changed)
  - quickbooks__balance_sheet: row 183, converted_amount: '-349998' -> '-255762'
  - quickbooks__balance_sheet: row 184, converted_amount: '-349998' -> '-255762'
- **Numbers change.** If `index` repeats the value of another row (2), in `quickbooks__balance_sheet`, `converted_amount` changes from -349998 to -255762 (and 145 more cells).
  - case 099: `duplicate` input '2' in `credit_memo_line_data.index` (changed)
  - quickbooks__balance_sheet: row 183, converted_amount: '-349998' -> '-255762'
  - quickbooks__balance_sheet: row 184, converted_amount: '-349998' -> '-255762'
- **Numbers change.** If a `credit_memo_line_data` row has an empty `_fivetran_synced`, in `quickbooks__balance_sheet`, `converted_amount` changes from -349998 to -255762 (and 145 more cells).
  - case 100: `empty` input '' in `credit_memo_line_data._fivetran_synced` (changed)
  - quickbooks__balance_sheet: row 183, converted_amount: '-349998' -> '-255762'
  - quickbooks__balance_sheet: row 184, converted_amount: '-349998' -> '-255762'
- **Numbers change.** If `_fivetran_synced` repeats the value of another row ('2020-09-08 14:31:25'), in `quickbooks__balance_sheet`, `converted_amount` changes from -349998 to -255762 (and 145 more cells).
  - case 101: `duplicate` input '2020-09-08 14:31:25' in `credit_memo_line_data._fivetran_synced` (changed)
  - quickbooks__balance_sheet: row 183, converted_amount: '-349998' -> '-255762'
  - quickbooks__balance_sheet: row 184, converted_amount: '-349998' -> '-255762'

Proof ID `e30a5b856086c42a` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/quickbooks@v0.19.0/out/integration_tests_dbt_project/proof.json`
