## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `quickbooks__balance_sheet`, the output has 384 rows instead of 480; the row for '2025-05-01' is missing. |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 268 valid inputs.**

For example: If the file is tables as given, in `quickbooks__balance_sheet`, the output has 384 rows instead of 480; the row for '2025-05-01' is missing.

Reproduce it: `fixwitness replay /tmp/rr/out/run1/runs/quickbooks_v0_17_1/out/integration_tests_dbt_project/proof.json`

Reason code: `SAMPLE_DIFFERS`

`integration_tests`: commit `9cd6f2c6aac8` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json`, `integration_tests/dbt_project.yml` and 3 more. dbt project: changed `int_quickbooks__credit_card_pymt_double_entry`, `int_quickbooks__invoice_double_entry`, `quickbooks__general_ledger`, `quickbooks__general_ledger_by_period`; compared `quickbooks__balance_sheet`, `quickbooks__cash_flow_statement`, `quickbooks__general_ledger`, `quickbooks__general_ledger_by_period`, `quickbooks__profit_and_loss`; SQL on warehouse; tables `bill_line_data` (bill_line_data.csv), `deposit_line_data` (deposit_line_data.csv), `credit_memo_line_data` (credit_memo_line_data.csv), `credit_memo_data` (credit_memo_data.csv), `sales_receipt_line_data` (sales_receipt_line_data.csv), `purchase_data` (purchase_data.csv), `bill_payment_data` (bill_payment_data.csv), `journal_entry_data` (journal_entry_data.csv), `payment_data` (payment_data.csv), `refund_receipt_line_data` (refund_receipt_line_data.csv), `bundle_item_data` (bundle_item_data.csv), `invoice_data` (invoice_data.csv), `sales_receipt_data` (sales_receipt_data.csv), `credit_card_payment_txn_data` (credit_card_payment_txn_data.csv), `bill_data` (bill_data.csv), `invoice_line_bundle_data` (invoice_line_bundle_data.csv), `item_data` (item_data.csv), `bundle_data` (bundle_data.csv), `vendor_credit_line_data` (vendor_credit_line_data.csv), `transfer_data` (transfer_data.csv), `purchase_line_data` (purchase_line_data.csv), `payment_line_data` (payment_line_data.csv), `vendor_credit_data` (vendor_credit_data.csv), `bill_payment_line_data` (bill_payment_line_data.csv), `deposit_data` (deposit_data.csv), `account_data` (account_data.csv), `invoice_line_data` (invoice_line_data.csv), `refund_receipt_data` (refund_receipt_data.csv), `journal_entry_line_data` (journal_entry_line_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 268 comparable valid inputs give the same output |
| Needs review | 4 of 4 inputs in review categories () differ |

- Note: ran 272 of 308 cases to stay within 10 minutes (the time budget ran out; one case of every column and category was kept first); give --time-budget a larger number, or 0 for no limit, to run them all

**Schema and config changes (read from the manifests, no data):**

- `int_quickbooks__credit_card_pymt_double_entry` reaches: `int_quickbooks__cash_flow_classifications`, `int_quickbooks__general_ledger_balances`, `int_quickbooks__general_ledger_date_spine`, `int_quickbooks__retained_earnings`, `quickbooks__balance_sheet`, `quickbooks__cash_flow_statement`, `quickbooks__general_ledger`, `quickbooks__general_ledger_by_period`, `quickbooks__profit_and_loss`
- `int_quickbooks__invoice_double_entry` reaches: `int_quickbooks__cash_flow_classifications`, `int_quickbooks__general_ledger_balances`, `int_quickbooks__general_ledger_date_spine`, `int_quickbooks__retained_earnings`, `quickbooks__balance_sheet`, `quickbooks__cash_flow_statement`, `quickbooks__general_ledger`, `quickbooks__general_ledger_by_period`, `quickbooks__profit_and_loss`
- `int_quickbooks__retained_earnings` reaches: `int_quickbooks__cash_flow_classifications`, `quickbooks__balance_sheet`, `quickbooks__cash_flow_statement`, `quickbooks__general_ledger_by_period`, `quickbooks__profit_and_loss`
- `quickbooks__general_ledger` reaches: `int_quickbooks__cash_flow_classifications`, `int_quickbooks__general_ledger_balances`, `int_quickbooks__general_ledger_date_spine`, `int_quickbooks__retained_earnings`, `quickbooks__balance_sheet`, `quickbooks__cash_flow_statement`, `quickbooks__general_ledger_by_period`, `quickbooks__profit_and_loss`
- `quickbooks__general_ledger_by_period` reaches: `int_quickbooks__cash_flow_classifications`, `quickbooks__balance_sheet`, `quickbooks__cash_flow_statement`, `quickbooks__profit_and_loss`
- affected but not compared by the data run: `int_quickbooks__cash_flow_classifications`, `int_quickbooks__credit_card_pymt_double_entry`, `int_quickbooks__general_ledger_balances`, `int_quickbooks__general_ledger_date_spine`, `int_quickbooks__invoice_double_entry`, `int_quickbooks__retained_earnings`

_Not checked: columns not known (select * and no declared columns), so column changes cannot be seen in: int_quickbooks__cash_flow_classifications, int_quickbooks__credit_card_pymt_double_entry, int_quickbooks__general_ledger_balances, int_quickbooks__general_ledger_date_spine, int_quickbooks__invoice_double_entry, int_quickbooks__retained_earnings; dbt tests, documentation, exposures, grants and hooks; how the warehouse treats a new materialization or type (only the declared change is reported); who queries the changed relations outside dbt (dashboards, other tools)._

**What could go wrong:**

- **Rows added or lost.** If the file is tables as given, in `quickbooks__balance_sheet`, the output has 384 rows instead of 480; the row for '2025-05-01' is missing.
  - case 000: `file-structure` input '<tables as given>' (changed)
  - quickbooks__balance_sheet: row count: 480 -> 384
  - quickbooks__balance_sheet: row 5, calendar_date: '2019-01-01' -> '2019-02-01'
  - the same change on 5 more input(s): case 004 (0), case 005 (no detail), case 006 (0), case 007 (0), case 008 (no detail)
- **Rows added or lost.** If `bill_id` is the number 0, in `quickbooks__balance_sheet`, the output has 0 rows instead of 96; the row for '2019-01-01' is missing.
  - case 001: `numeric-format` input '0' in `bill_line_data.bill_id` (changed); input shrunk to the rows that show it
  - quickbooks__balance_sheet: row count: 480 -> 384
  - quickbooks__balance_sheet: row 5, calendar_date: '2019-01-01' -> '2019-02-01'
  - the same change on 1 more input(s): case 003 (126)

Proof ID `02368175b8dcdb4d` · re-check with `fixwitness replay /tmp/rr/out/run1/runs/quickbooks_v0_17_1/out/integration_tests_dbt_project/proof.json`
