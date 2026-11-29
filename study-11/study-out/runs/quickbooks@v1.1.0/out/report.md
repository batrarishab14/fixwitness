## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `quickbooks__ap_ar_enhanced`, `is_overdue` changes from 'true' to 'false' (and 19 more cells). |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 293 valid inputs.**

For example: If the file is tables as given, in `quickbooks__ap_ar_enhanced`, `is_overdue` changes from 'true' to 'false' (and 19 more cells).

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/quickbooks@v1.1.0/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `e7b6059ae479` (original) vs working tree (fix); changed: `.quickstart/quickstart.yml`, `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `docs/catalog.json` and 4 more. dbt project: changed `quickbooks__ap_ar_enhanced`; compared `quickbooks__ap_ar_enhanced`; SQL on warehouse; tables `bill_payment_data` (bill_payment_data.csv), `bill_line_data` (bill_line_data.csv), `invoice_linked_txn_data` (invoice_linked_txn_data.csv), `department_data` (department_data.csv), `bill_data` (bill_data.csv), `estimate_data` (estimate_data.csv), `payment_data` (payment_data.csv), `address_data` (address_data.csv), `bill_payment_line_data` (bill_payment_line_data.csv), `vendor_data` (vendor_data.csv), `customer_data` (customer_data.csv), `payment_line_data` (payment_line_data.csv), `invoice_data` (invoice_data.csv), `bill_linked_txn_data` (bill_linked_txn_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 293 comparable valid inputs give the same output |
| Needs review | 8 of 8 inputs in review categories () differ |

**What could go wrong:**

- **Values change.** If the file is tables as given, in `quickbooks__ap_ar_enhanced`, `is_overdue` changes from 'true' to 'false' (and 19 more cells).
  - case 000: `file-structure` input '<tables as given>' in `None` (changed)
  - quickbooks__ap_ar_enhanced: row 3, is_overdue: 'true' -> 'false'
  - quickbooks__ap_ar_enhanced: row 3, days_overdue: '2173' -> '0'
- **Values change.** If `id` is the number 0, in `quickbooks__ap_ar_enhanced`, `is_overdue` for 'invoice' changes from 'true' to 'false' (and 1 more cell).
  - case 001: `numeric-format` input '0' in `bill_payment_data.id` (changed); input shrunk to the rows that show it
  - quickbooks__ap_ar_enhanced: row 3, is_overdue: 'true' -> 'false'
  - quickbooks__ap_ar_enhanced: row 3, days_overdue: '2173' -> '0'
- **Values change.** If a `bill_payment_data` row has an empty `id`, in `quickbooks__ap_ar_enhanced`, `is_overdue` for 'invoice' changes from 'true' to 'false' (and 1 more cell).
  - case 002: `empty` input '' in `bill_payment_data.id` (changed); input shrunk to the rows that show it
  - quickbooks__ap_ar_enhanced: row 3, is_overdue: 'true' -> 'false'
  - quickbooks__ap_ar_enhanced: row 3, days_overdue: '2173' -> '0'
- **Values change.** If `id` repeats the value of another row (23), in `quickbooks__ap_ar_enhanced`, `is_overdue` for 'invoice' changes from 'true' to 'false' (and 1 more cell).
  - case 003: `duplicate` input '23' in `bill_payment_data.id` (changed); input shrunk to the rows that show it
  - quickbooks__ap_ar_enhanced: row 3, is_overdue: 'true' -> 'false'
  - quickbooks__ap_ar_enhanced: row 3, days_overdue: '2173' -> '0'
- **Values change.** If `check_bank_account_id` is the number 0, in `quickbooks__ap_ar_enhanced`, `is_overdue` for 'invoice' changes from 'true' to 'false' (and 1 more cell).
  - case 004: `numeric-format` input '0' in `bill_payment_data.check_bank_account_id` (changed); input shrunk to the rows that show it
  - quickbooks__ap_ar_enhanced: row 3, is_overdue: 'true' -> 'false'
  - quickbooks__ap_ar_enhanced: row 3, days_overdue: '2173' -> '0'
- **Values change.** If a `bill_payment_data` row has an empty `check_bank_account_id`, in `quickbooks__ap_ar_enhanced`, `is_overdue` for 'invoice' changes from 'true' to 'false' (and 1 more cell).
  - case 005: `empty` input '' in `bill_payment_data.check_bank_account_id` (changed); input shrunk to the rows that show it
  - quickbooks__ap_ar_enhanced: row 3, is_overdue: 'true' -> 'false'
  - quickbooks__ap_ar_enhanced: row 3, days_overdue: '2173' -> '0'
- **Values change.** If `check_bank_account_id` repeats the value of another row (28), in `quickbooks__ap_ar_enhanced`, `is_overdue` changes from 'true' to 'false' (and 19 more cells).
  - case 006: `duplicate` input '28' in `bill_payment_data.check_bank_account_id` (changed)
  - quickbooks__ap_ar_enhanced: row 3, is_overdue: 'true' -> 'false'
  - quickbooks__ap_ar_enhanced: row 3, days_overdue: '2173' -> '0'
- **Values change.** If a `bill_payment_data` row has an empty `credit_card_account_id`, in `quickbooks__ap_ar_enhanced`, `is_overdue` changes from 'true' to 'false' (and 19 more cells).
  - case 007: `empty` input '' in `bill_payment_data.credit_card_account_id` (changed)
  - quickbooks__ap_ar_enhanced: row 3, is_overdue: 'true' -> 'false'
  - quickbooks__ap_ar_enhanced: row 3, days_overdue: '2173' -> '0'

Proof ID `5bfd2275838a7d6d` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/quickbooks@v1.1.0/out/integration_tests_dbt_project/proof.json`
