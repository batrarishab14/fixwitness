## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If `id` is the number 0, in `quickbooks__balance_sheet`, the output has 95 rows instead of 0; a new row for '2019-01-01' appears. |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


`integration_tests`: commit `d6668e1256d3` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/index.html`, `docs/manifest.json` and 23 more. dbt project: changed `int_quickbooks__credit_card_pymt_double_entry`, `quickbooks__expenses_sales_enhanced`, `quickbooks__general_ledger`, `stg_quickbooks__credit_card_payment_txn`, `stg_quickbooks__credit_card_payment_txn_tmp`; compared `quickbooks__balance_sheet`, `quickbooks__cash_flow_statement`, `quickbooks__expenses_sales_enhanced`, `quickbooks__general_ledger`, `quickbooks__general_ledger_by_period`, `quickbooks__profit_and_loss`; SQL on warehouse; tables `bill_payment_data` (bill_payment_data.csv), `credit_memo_line_data` (credit_memo_line_data.csv), `account_data` (account_data.csv), `vendor_credit_data` (vendor_credit_data.csv), `bill_linked_txn_data` (bill_linked_txn_data.csv), `sales_receipt_line_data` (sales_receipt_line_data.csv), `deposit_data` (deposit_data.csv), `credit_card_payment_txn_data` (credit_card_payment_txn_data.csv), `payment_data` (payment_data.csv), `customer_data` (customer_data.csv), `payment_line_data` (payment_line_data.csv), `department_data` (department_data.csv), `refund_receipt_data` (refund_receipt_data.csv), `bill_data` (bill_data.csv), `invoice_line_bundle_data` (invoice_line_bundle_data.csv), `invoice_line_data` (invoice_line_data.csv), `bundle_item_data` (bundle_item_data.csv), `purchase_line_data` (purchase_line_data.csv), `deposit_line_data` (deposit_line_data.csv), `invoice_data` (invoice_data.csv), `bill_payment_line_data` (bill_payment_line_data.csv), `refund_receipt_line_data` (refund_receipt_line_data.csv), `journal_entry_line_data` (journal_entry_line_data.csv), `vendor_data` (vendor_data.csv), `bill_line_data` (bill_line_data.csv), `purchase_data` (purchase_data.csv), `bundle_data` (bundle_data.csv), `sales_receipt_data` (sales_receipt_data.csv), `journal_entry_data` (journal_entry_data.csv), `credit_memo_data` (credit_memo_data.csv), `item_data` (item_data.csv), `vendor_credit_line_data` (vendor_credit_line_data.csv), `transfer_data` (transfer_data.csv)

| Check | Result |
|---|---|
| Security | not checked (attack payloads turned off) |
| Data unchanged | FAIL: 0 of 27 comparable valid inputs give the same output |
| Not comparable | 584 valid inputs made the original fail too |

**Why:** the fix changes output on 27 valid inputs.

- Note: the original failed on the sample itself: fixwitness.sqlrun: value '2021-01-01' in bill_data.doc_number is not an integer
- Note: 584 valid inputs could not be compared because the original failed on them

**What could go wrong:**

- **Rows added or lost.** If `id` is the number 0, in `quickbooks__balance_sheet`, the output has 95 rows instead of 0; a new row for '2019-01-01' appears.
  - case 422: `numeric-format` input '0' in `bill_data.id` (changed); input shrunk to the rows that show it
  - quickbooks__general_ledger: row count: 120 -> 130
  - quickbooks__general_ledger: row 3, running_balance: '-133288' -> '-133466'
- **Rows added or lost.** If a `bill_data` row has an empty `id`, in `quickbooks__balance_sheet`, the output has 95 rows instead of 0; a new row for '2019-01-01' appears.
  - case 423: `empty` input '' in `bill_data.id` (changed); input shrunk to the rows that show it
  - quickbooks__general_ledger: row count: 120 -> 130
  - quickbooks__general_ledger: row 3, running_balance: '-133288' -> '-133466'
- **Rows added or lost.** If `id` repeats the value of another row (19), in `quickbooks__balance_sheet`, the output has 95 rows instead of 0; a new row for '2019-01-01' appears.
  - case 424: `duplicate` input '19' in `bill_data.id` (changed); input shrunk to the rows that show it
  - quickbooks__general_ledger: row count: 120 -> 130
  - quickbooks__general_ledger: row 3, running_balance: '-133288' -> '-133466'
- **Rows added or lost.** If a `bill_data` row has an empty `_fivetran_deleted`, in `quickbooks__general_ledger`, the output has 130 rows instead of 120; a new row for 'ee5cda0b2fdd7ffa12dbd7c97dc721bb' appears.
  - case 425: `empty` input '' in `bill_data._fivetran_deleted` (changed)
  - quickbooks__general_ledger: row count: 120 -> 130
  - quickbooks__general_ledger: row 3, running_balance: '-133288' -> '-133466'
- **Rows added or lost.** If `_fivetran_deleted` repeats the value of another row ('TRUE'), in `quickbooks__general_ledger`, the output has 130 rows instead of 120; a new row for 'ee5cda0b2fdd7ffa12dbd7c97dc721bb' appears.
  - case 426: `duplicate` input 'TRUE' in `bill_data._fivetran_deleted` (changed)
  - quickbooks__general_ledger: row count: 120 -> 130
  - quickbooks__general_ledger: row 3, running_balance: '-133288' -> '-133466'
- **Rows added or lost.** If two `bill_data` rows of the same group have `_fivetran_deleted` = 'TRUE' and 'true', in `quickbooks__general_ledger`, the output has 130 rows instead of 120; a new row for 'ee5cda0b2fdd7ffa12dbd7c97dc721bb' appears.
  - case 427: `pairs` input 'TRUE | true' in `bill_data._fivetran_deleted` (changed)
  - quickbooks__general_ledger: row count: 120 -> 130
  - quickbooks__general_ledger: row 3, running_balance: '-133288' -> '-133466'
- **Rows added or lost.** If a `bill_data` row has an empty `_fivetran_synced`, in `quickbooks__general_ledger`, the output has 130 rows instead of 120; a new row for 'ee5cda0b2fdd7ffa12dbd7c97dc721bb' appears.
  - case 428: `empty` input '' in `bill_data._fivetran_synced` (changed)
  - quickbooks__general_ledger: row count: 120 -> 130
  - quickbooks__general_ledger: row 3, running_balance: '-133288' -> '-133466'
- **Rows added or lost.** If `_fivetran_synced` repeats the value of another row ('2020-06-23 3:58:57'), in `quickbooks__general_ledger`, the output has 130 rows instead of 120; a new row for 'ee5cda0b2fdd7ffa12dbd7c97dc721bb' appears.
  - case 429: `duplicate` input '2020-06-23 3:58:57' in `bill_data._fivetran_synced` (changed)
  - quickbooks__general_ledger: row count: 120 -> 130
  - quickbooks__general_ledger: row 3, running_balance: '-133288' -> '-133466'

Proof ID `23ffd1f3aae1c055` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/quickbooks@v0.18.1/out/integration_tests_dbt_project/proof.json`
