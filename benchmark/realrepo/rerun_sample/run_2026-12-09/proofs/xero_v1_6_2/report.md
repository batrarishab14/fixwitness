## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | INCONCLUSIVE | no valid input could be compared (the original failed on all of them: fixwitness.sqlrun: query failed: UndefinedColumn: column pivoted_tracking_categories.region does not exist); SQL written for a warehouse needs --dialect NAME (snowflake, bigquery, ...) and sqlglot |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**No valid input could be compared (the original failed on all of them: fixwitness.sqlrun: query failed: UndefinedColumn: column pivoted_tracking_categories.region does not exist); SQL written for a warehouse needs --dialect NAME (snowflake, bigquery, ...) and sqlglot.**

Reason code: `NO_COMPARABLE_INPUT`

`integration_tests`: commit `77b35b62cf96` (original) vs working tree (fix); changed: `.changes/1.6.2.yml`, `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json` and 5 more. dbt project: changed `int_xero__invoice_line_item_pivoted_tracking_categories`, `int_xero__journal_cash_line_pivoted_tracking_categories`, `int_xero__journal_line_pivoted_tracking_categories`; compared `xero__balance_sheet_report`, `xero__cash_general_ledger`, `xero__general_ledger`, `xero__invoice_line_items`, `xero__profit_and_loss_report`; SQL on warehouse; tables `xero_account_data` (xero_account_data.csv), `xero_journal_line_has_tracking_category_data` (xero_journal_line_has_tracking_category_data.csv), `xero_journal_line_data` (xero_journal_line_data.csv), `xero_journal_cash_line_has_tracking_category_data` (xero_journal_cash_line_has_tracking_category_data.csv), `xero_invoice_line_item_has_tracking_category_data` (xero_invoice_line_item_has_tracking_category_data.csv), `xero_journal_cash_data` (xero_journal_cash_data.csv), `xero_journal_cash_line_data` (xero_journal_cash_line_data.csv), `xero_journal_data` (xero_journal_data.csv), `xero_invoice_data` (xero_invoice_data.csv), `xero_credit_note_data` (xero_credit_note_data.csv), `xero_tracking_category_has_option_data` (xero_tracking_category_has_option_data.csv), `xero_tracking_category_option_data` (xero_tracking_category_option_data.csv), `xero_bank_transaction_data` (xero_bank_transaction_data.csv), `xero_contact_data` (xero_contact_data.csv), `xero_tracking_category_data` (xero_tracking_category_data.csv), `xero_invoice_line_item_data` (xero_invoice_line_item_data.csv), `xero_organization_data` (xero_organization_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 0 comparable valid inputs give the same output |
| Not comparable | 304 valid inputs made the original fail too |
| Needs review | 0 of 4 inputs in review categories () differ |

- Note: the original failed on the sample itself: fixwitness.sqlrun: query failed: UndefinedColumn: column pivoted_tracking_categories.region does not exist
LINE 85:                 , pivoted_tracking_categories.region 
                           ^
- Note: 304 valid inputs could not be compared because the original failed on them

**Schema and config changes (read from the manifests, no data):**

- `int_xero__invoice_line_item_pivoted_tracking_categories` reaches: `xero__invoice_line_items`
- `int_xero__journal_cash_line_pivoted_tracking_categories` reaches: `xero__cash_general_ledger`
- `int_xero__journal_line_pivoted_tracking_categories` reaches: `xero__balance_sheet_report`, `xero__general_ledger`, `xero__profit_and_loss_report`
- affected but not compared by the data run: `int_xero__invoice_line_item_pivoted_tracking_categories`, `int_xero__journal_cash_line_pivoted_tracking_categories`, `int_xero__journal_line_pivoted_tracking_categories`

_Not checked: columns not known (select * and no declared columns), so column changes cannot be seen in: int_xero__invoice_line_item_pivoted_tracking_categories, int_xero__journal_cash_line_pivoted_tracking_categories, int_xero__journal_line_pivoted_tracking_categories; dbt tests, documentation, exposures, grants and hooks; how the warehouse treats a new materialization or type (only the declared change is reported); who queries the changed relations outside dbt (dashboards, other tools)._

Proof ID `10a697468bc39bf7` · re-check with `fixwitness replay /tmp/rr/out/run1/runs/xero_v1_6_2/out/integration_tests_dbt_project/proof.json`
