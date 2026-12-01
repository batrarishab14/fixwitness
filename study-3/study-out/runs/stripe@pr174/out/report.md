## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `stripe__customer_overview`, the output has 13 rows instead of 18; the row for 'cus_IzaB1l1LWzI6DZ' is missing. |

Not checked: `README.md` (documentation)

---

### `integration_tests (dbt project)`


**The fix changes output on 3 valid inputs.**

For example: If the file is tables as given, in `stripe__customer_overview`, the output has 13 rows instead of 18; the row for 'cus_IzaB1l1LWzI6DZ' is missing.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/stripe@pr174/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `7f5d6ae0d474` (original) vs working tree (fix); changed: `.changes/1.11.0.yml`, `README.md`, `dbt_project.yml`, `integration_tests/dbt_project.yml`, `models/stripe__customer_overview.sql`. dbt project: changed `stripe__customer_overview`; compared `stripe__customer_overview`; SQL on warehouse; tables `payment_intent_data` (payment_intent_data.csv), `card_data` (card_data.csv), `subscription_history_data` (subscription_history_data.csv), `charge_data` (charge_data.csv), `payout_balance_transaction_data` (payout_balance_transaction_data.csv), `payment_method_card_data` (payment_method_card_data.csv), `refund_data` (refund_data.csv), `dispute_data` (dispute_data.csv), `account_data` (account_data.csv), `payment_method_data` (payment_method_data.csv), `customer_data` (customer_data.csv), `payout_data` (payout_data.csv), `invoice_data` (invoice_data.csv), `transfer_data` (transfer_data.csv), `balance_transaction_data` (balance_transaction_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 296 of 299 comparable valid inputs give the same output |
| Needs review | 0 of 9 inputs in review categories () differ |

**What could go wrong:**

- **Rows added or lost.** If the file is tables as given, in `stripe__customer_overview`, the output has 13 rows instead of 18; the row for 'cus_IzaB1l1LWzI6DZ' is missing.
  - case 000: `file-structure` input '<tables as given>' (changed)
  - stripe__customer_overview: row count: 18 -> 13
  - stripe__customer_overview: row 1, total_sales: '2040000' -> '21130318'
- **Rows added or lost.** If two `charge_data` rows of the same group have `customer_id` = 'cus_IzaB1l1LWzI6DZ' and 'CUS_IZAB1L1LWZI6DZ', in `stripe__customer_overview`, the output has 1 row instead of 2; the row for 'No Customer ID' is missing.
  - case 099: `pairs` input 'cus_IzaB1l1LWzI6DZ | CUS_IZAB1L1LWZI6DZ' in `charge_data.customer_id` (changed); input shrunk to the rows that show it
  - stripe__customer_overview: row count: 14 -> 13
  - stripe__customer_overview: row 1, total_sales: '18972794' -> '21012794'
- **Rows added or lost.** If every `id` in `customer_data` is empty (NULL), in `stripe__customer_overview`, the output has 3 rows instead of 4; the row for 'No Customer ID' is missing.
  - case 206: `null-column` input '<all NULL>' in `customer_data.id` (changed); input shrunk to the rows that show it
  - stripe__customer_overview: row count: 5 -> 4
  - stripe__customer_overview: row 4, total_sales: '13238085' -> '21130318'

Proof ID `e434793b1ed64f24` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/stripe@pr174/out/integration_tests_dbt_project/proof.json`
