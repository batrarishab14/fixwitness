## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | INCONCLUSIVE | not exercisable with this data: no input reaches what the change touched ('acctpay', 'acctrec', 'bank' and 13 more), so identical output proves nothing about it; add rows that have it |

Not checked: `CHANGELOG.md` (documentation); `DECISIONLOG.md` (documentation); `README.md` (documentation); `integration_tests/.gitignore` (not code)

---

### `integration_tests (dbt project)`


**Not exercisable with this data: no input reaches what the change touched ('acctpay', 'acctrec', 'bank' and 13 more), so identical output proves nothing about it; add rows that have it.**

`integration_tests`: commit `986fb90aab6e` (original) vs working tree (fix); changed: `CHANGELOG.md`, `DECISIONLOG.md`, `README.md`, `dbt_project.yml`, `integration_tests/.gitignore` and 20 more. dbt project: changed `netsuite2__balance_sheet`, `netsuite2__income_statement`, `netsuite2__transaction_details`, `stg_netsuite2__transactions`; compared `netsuite2__balance_sheet`, `netsuite2__income_statement`, `netsuite2__transaction_details`; SQL on warehouse; tables `netsuite2_consolidated_exchange_rate_data` (netsuite2_consolidated_exchange_rate_data.csv), `netsuite2_item_data` (netsuite2_item_data.csv), `netsuite2_subsidiary_data` (netsuite2_subsidiary_data.csv), `netsuite2_account_type_data` (netsuite2_account_type_data.csv), `netsuite2_entity_address_data` (netsuite2_entity_address_data.csv), `netsuite2_vendor_data` (netsuite2_vendor_data.csv), `netsuite2_classification_data` (netsuite2_classification_data.csv), `netsuite2_transaction_data` (netsuite2_transaction_data.csv), `netsuite2_currency_data` (netsuite2_currency_data.csv), `netsuite2_account_data` (netsuite2_account_data.csv), `netsuite2_tran_acct_line_data` (netsuite2_tran_acct_line_data.csv), `netsuite2_accounting_period_fiscal_cal_data` (netsuite2_accounting_period_fiscal_cal_data.csv), `netsuite2_department_data` (netsuite2_department_data.csv), `netsuite2_location_main_address_data` (netsuite2_location_main_address_data.csv), `netsuite2_customer_data` (netsuite2_customer_data.csv), `netsuite2_accounting_period_data` (netsuite2_accounting_period_data.csv), `netsuite2_location_data` (netsuite2_location_data.csv), `netsuite2_nexus_data` (netsuite2_nexus_data.csv), `netsuite2_vendor_category_data` (netsuite2_vendor_category_data.csv), `netsuite2_transaction_line_data` (netsuite2_transaction_line_data.csv)

| Check | Result |
|---|---|
| Data unchanged | PASS: 308 of 308 comparable valid inputs give the same output |

Proof ID `99e2ae1bbb2a9b28` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/netsuite@pr202/out/integration_tests_dbt_project/proof.json`
