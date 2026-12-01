## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `xero__balance_sheet_report`, the output has 190 rows instead of 169; a new row for '2026-02-01' appears. |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 293 valid inputs.**

For example: If the file is tables as given, in `xero__balance_sheet_report`, the output has 190 rows instead of 169; a new row for '2026-02-01' appears.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/xero@pr80/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `ef8819e4776a` (original) vs working tree (fix); changed: `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json` and 3 more. dbt project: changed `xero__balance_sheet_report`; compared `xero__balance_sheet_report`; SQL on warehouse; tables `xero_organization_data` (xero_organization_data.csv), `xero_tracking_category_data` (xero_tracking_category_data.csv), `xero_tracking_category_option_data` (xero_tracking_category_option_data.csv), `xero_invoice_data` (xero_invoice_data.csv), `xero_contact_data` (xero_contact_data.csv), `xero_journal_line_has_tracking_category_data` (xero_journal_line_has_tracking_category_data.csv), `xero_journal_line_data` (xero_journal_line_data.csv), `xero_tracking_category_has_option_data` (xero_tracking_category_has_option_data.csv), `xero_bank_transaction_data` (xero_bank_transaction_data.csv), `xero_account_data` (xero_account_data.csv), `xero_credit_note_data` (xero_credit_note_data.csv), `xero_journal_data` (xero_journal_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 5 of 298 comparable valid inputs give the same output |
| Not comparable | 4 valid inputs made the original fail too |
| Needs review | 6 of 6 inputs in review categories () differ |

- Note: 4 valid inputs could not be compared because the original failed on them

**What could go wrong:**

- **Rows added or lost.** If the file is tables as given, in `xero__balance_sheet_report`, the output has 190 rows instead of 169; a new row for '2026-02-01' appears.
  - case 000: `file-structure` input '<tables as given>' (changed)
  - xero__balance_sheet_report: row count: 169 -> 190
  - xero__balance_sheet_report: row 1, account_name: 'Retained Earnings' -> 'Current Year Earnings'
  - the same change on 6 more input(s): case 012 (first row repeated), case 013 (a; "b"), case 014 (no detail), case 015 (20fd4c53-9ae2-4229-8d9e-9d7cb6421f14), case 016 (8e91ad4b-6d04-4b77-918a-5127b24f35ec ...), ...
- **Values change.** If two `xero_organization_data` rows of the same group have `organisation_id` = 'dab0e928-c82f-4c46-83fd-36ee9674d745' and 'DAB0E928-C82F-4C46-83FD-36EE9674D745', in `xero__balance_sheet_report`, `account_name` for '2020-01-01' changes from 'Retained Earnings' to 'Current Year Earnings' (and 1 more cell).
  - case 002: `pairs` input 'dab0e928-c82f-4c46-83fd-36ee9674d745 | DAB0E928-C82F-4C46-83FD-36EE9674D745' in `xero_organization_data.organisation_id` (changed); input shrunk to the rows that show it
  - xero__balance_sheet_report: row count: 169 -> 190
  - xero__balance_sheet_report: row 1, account_name: 'Retained Earnings' -> 'Current Year Earnings'

Proof ID `453d21e3882c1d11` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/xero@pr80/out/integration_tests_dbt_project/proof.json`
