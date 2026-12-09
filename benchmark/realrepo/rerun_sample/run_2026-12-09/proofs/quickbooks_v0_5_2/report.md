## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `quickbooks__general_ledger`, column `transaction_id` disappears. |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 281 valid inputs.**

For example: If the file is tables as given, in `quickbooks__general_ledger`, column `transaction_id` disappears.

Reproduce it: `fixwitness replay /tmp/rr/out/run1/runs/quickbooks_v0_5_2/out/integration_tests_dbt_project/proof.json`

Reason code: `SAMPLE_DIFFERS`

`integration_tests`: commit `afc208314ae4` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/index.html`, `docs/manifest.json` and 3 more. dbt project: changed `quickbooks__general_ledger`; compared `quickbooks__balance_sheet`, `quickbooks__general_ledger`, `quickbooks__general_ledger_by_period`, `quickbooks__profit_and_loss`; SQL on warehouse; tables `bill_line_data` (bill_line_data.csv), `deposit_line_data` (deposit_line_data.csv), `credit_memo_line_data` (credit_memo_line_data.csv), `credit_memo_data` (credit_memo_data.csv), `sales_receipt_line_data` (sales_receipt_line_data.csv), `purchase_data` (purchase_data.csv), `bill_payment_data` (bill_payment_data.csv), `journal_entry_data` (journal_entry_data.csv), `payment_data` (payment_data.csv), `refund_receipt_line_data` (refund_receipt_line_data.csv), `bundle_item_data` (bundle_item_data.csv), `invoice_data` (invoice_data.csv), `sales_receipt_data` (sales_receipt_data.csv), `bill_data` (bill_data.csv), `invoice_line_bundle_data` (invoice_line_bundle_data.csv), `item_data` (item_data.csv), `bundle_data` (bundle_data.csv), `vendor_credit_line_data` (vendor_credit_line_data.csv), `transfer_data` (transfer_data.csv), `purchase_line_data` (purchase_line_data.csv), `payment_line_data` (payment_line_data.csv), `vendor_credit_data` (vendor_credit_data.csv), `bill_payment_line_data` (bill_payment_line_data.csv), `deposit_data` (deposit_data.csv), `account_data` (account_data.csv), `invoice_line_data` (invoice_line_data.csv), `refund_receipt_data` (refund_receipt_data.csv), `journal_entry_line_data` (journal_entry_line_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 281 comparable valid inputs give the same output |
| Needs review | 27 of 27 inputs in review categories () differ |

**Schema and config changes (read from the manifests, no data):**

- `quickbooks__general_ledger` reaches: `int_quickbooks__general_ledger_balances`, `int_quickbooks__general_ledger_date_spine`, `int_quickbooks__retained_earnings`, `quickbooks__balance_sheet`, `quickbooks__general_ledger_by_period`, `quickbooks__profit_and_loss`
- affected but not compared by the data run: `int_quickbooks__general_ledger_balances`, `int_quickbooks__general_ledger_date_spine`, `int_quickbooks__retained_earnings`

_Not checked: columns not known (select * and no declared columns), so column changes cannot be seen in: int_quickbooks__general_ledger_balances, int_quickbooks__general_ledger_date_spine, int_quickbooks__retained_earnings; dbt tests, documentation, exposures, grants and hooks; how the warehouse treats a new materialization or type (only the declared change is reported); who queries the changed relations outside dbt (dashboards, other tools)._

**What could go wrong:**

- **Values change.** If the file is tables as given, in `quickbooks__general_ledger`, column `transaction_id` disappears.
  - case 000: `file-structure` input '<tables as given>' (changed)
  - quickbooks__general_ledger: header: [['unique_id', 'transaction_id', 'transaction_index', 'transaction_date', 'customer_id', 'vendor_id', 'amount', 'account_id', 'account_number', 'account_name', '...
  - the same change on 7 more input(s): case 001 (0), case 003 (126), case 004 (0), case 005 (no detail), case 006 (0), ...

Proof ID `e65c756c76191b09` · re-check with `fixwitness replay /tmp/rr/out/run1/runs/quickbooks_v0_5_2/out/integration_tests_dbt_project/proof.json`
