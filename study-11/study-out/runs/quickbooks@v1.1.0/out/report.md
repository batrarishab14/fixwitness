## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `quickbooks__ap_ar_enhanced`, `is_overdue` changes from 'true' to 'false' (and 19 more cells). |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


`integration_tests`: commit `e7b6059ae479` (original) vs working tree (fix); changed: `.quickstart/quickstart.yml`, `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `docs/catalog.json` and 4 more. dbt project: changed `quickbooks__ap_ar_enhanced`; compared `quickbooks__ap_ar_enhanced`; SQL on warehouse; tables `bill_payment_data` (bill_payment_data.csv), `bill_line_data` (bill_line_data.csv), `invoice_linked_txn_data` (invoice_linked_txn_data.csv), `department_data` (department_data.csv), `bill_data` (bill_data.csv), `estimate_data` (estimate_data.csv), `payment_data` (payment_data.csv), `address_data` (address_data.csv), `bill_payment_line_data` (bill_payment_line_data.csv), `vendor_data` (vendor_data.csv), `customer_data` (customer_data.csv), `payment_line_data` (payment_line_data.csv), `invoice_data` (invoice_data.csv), `bill_linked_txn_data` (bill_linked_txn_data.csv)

| Check | Result |
|---|---|
| Security | not checked (attack payloads turned off) |
| Data unchanged | FAIL: 0 of 589 comparable valid inputs give the same output |
| Needs review | 12 of 12 inputs in review categories () differ |

**Why:** the fix changes output on 589 valid inputs.

**What could go wrong:**

- **Values change.** If the file is tables as given, in `quickbooks__ap_ar_enhanced`, `is_overdue` changes from 'true' to 'false' (and 19 more cells).
  - case 000: `file-structure` input '<tables as given>' in `None` (changed)
  - quickbooks__ap_ar_enhanced: row 3, is_overdue: 'true' -> 'false'
  - quickbooks__ap_ar_enhanced: row 3, days_overdue: '2173' -> '0'
- **Values change.** If `id` is the number 0, in `quickbooks__ap_ar_enhanced`, `is_overdue` for 'invoice' changes from 'true' to 'false' (and 1 more cell).
  - case 001: `numeric-format` input '0' in `bill_payment_data.id` (changed); input shrunk to the rows that show it
  - quickbooks__ap_ar_enhanced: row 3, is_overdue: 'true' -> 'false'
  - quickbooks__ap_ar_enhanced: row 3, days_overdue: '2173' -> '0'
- **Values change.** If `id` has extra spaces (' 42 '), in `quickbooks__ap_ar_enhanced`, `is_overdue` for 'invoice' changes from 'true' to 'false' (and 1 more cell).
  - case 002: `whitespace` input ' 42 ' in `bill_payment_data.id` (changed); input shrunk to the rows that show it
  - quickbooks__ap_ar_enhanced: row 3, is_overdue: 'true' -> 'false'
  - quickbooks__ap_ar_enhanced: row 3, days_overdue: '2173' -> '0'
- **Values change.** If a `bill_payment_data` row has an empty `id`, in `quickbooks__ap_ar_enhanced`, `is_overdue` for 'invoice' changes from 'true' to 'false' (and 1 more cell).
  - case 003: `empty` input '' in `bill_payment_data.id` (changed); input shrunk to the rows that show it
  - quickbooks__ap_ar_enhanced: row 3, is_overdue: 'true' -> 'false'
  - quickbooks__ap_ar_enhanced: row 3, days_overdue: '2173' -> '0'
- **Values change.** If `id` repeats the value of another row (23), in `quickbooks__ap_ar_enhanced`, `is_overdue` for 'invoice' changes from 'true' to 'false' (and 1 more cell).
  - case 004: `duplicate` input '23' in `bill_payment_data.id` (changed); input shrunk to the rows that show it
  - quickbooks__ap_ar_enhanced: row 3, is_overdue: 'true' -> 'false'
  - quickbooks__ap_ar_enhanced: row 3, days_overdue: '2173' -> '0'
- **Values change.** If a `bill_payment_data` row has an empty `_fivetran_deleted`, in `quickbooks__ap_ar_enhanced`, `is_overdue` for 'invoice' changes from 'true' to 'false' (and 1 more cell).
  - case 005: `empty` input '' in `bill_payment_data._fivetran_deleted` (changed); input shrunk to the rows that show it
  - quickbooks__ap_ar_enhanced: row 3, is_overdue: 'true' -> 'false'
  - quickbooks__ap_ar_enhanced: row 3, days_overdue: '2173' -> '0'
- **Values change.** If `_fivetran_deleted` repeats the value of another row ('TRUE'), in `quickbooks__ap_ar_enhanced`, `is_overdue` changes from 'true' to 'false' (and 21 more cells).
  - case 006: `duplicate` input 'TRUE' in `bill_payment_data._fivetran_deleted` (changed)
  - quickbooks__ap_ar_enhanced: row 3, is_overdue: 'true' -> 'false'
  - quickbooks__ap_ar_enhanced: row 3, days_overdue: '2173' -> '0'
- **Values change.** If two `bill_payment_data` rows of the same group have `_fivetran_deleted` = 'TRUE' and 'true', in `quickbooks__ap_ar_enhanced`, `is_overdue` changes from 'true' to 'false' (and 21 more cells).
  - case 007: `pairs` input 'TRUE | true' in `bill_payment_data._fivetran_deleted` (changed)
  - quickbooks__ap_ar_enhanced: row 3, is_overdue: 'true' -> 'false'
  - quickbooks__ap_ar_enhanced: row 3, days_overdue: '2173' -> '0'

Proof ID `1840178259f94172` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/quickbooks@v1.1.0/out/integration_tests_dbt_project/proof.json`
