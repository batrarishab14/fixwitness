## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If `recordno` is the number 0, in `sage_intacct__general_ledger_by_period`, the output has 60 rows instead of 2; a new row for 20000 appears. |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 251 valid inputs.**

For example: If `recordno` is the number 0, in `sage_intacct__general_ledger_by_period`, the output has 60 rows instead of 2; a new row for 20000 appears.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/sage_intacct@v0.5.0/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `b77ddf2c9d56` (original) vs working tree (fix); changed: `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json` and 7 more. dbt project: changed `int_sage_intacct__general_ledger_date_spine`; compared `sage_intacct__balance_sheet`, `sage_intacct__general_ledger_by_period`, `sage_intacct__profit_and_loss`; SQL on warehouse; tables `sage_intacct__gl_batch` (sage_intacct__gl_batch.csv), `sage_intacct__gl_account` (sage_intacct__gl_account.csv), `sage_intacct__gl_detail` (sage_intacct__gl_detail.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 251 comparable valid inputs give the same output |
| Needs review | 57 of 57 inputs in review categories () differ |

**What could go wrong:**

- **Rows added or lost.** If `recordno` is the number 0, in `sage_intacct__general_ledger_by_period`, the output has 60 rows instead of 2; a new row for 20000 appears.
  - case 000: `numeric-format` input '0' in `sage_intacct__gl_batch.recordno` (changed); input shrunk to the rows that show it
  - sage_intacct__general_ledger_by_period: row count: 6 -> 180
  - sage_intacct__general_ledger_by_period: row 1, date_year: '2026-01-01' -> '2021-01-01'
- **Rows added or lost.** If a `sage_intacct__gl_batch` row has an empty `_fivetran_deleted`, in `sage_intacct__general_ledger_by_period`, the output has 60 rows instead of 2; a new row for 20000 appears.
  - case 003: `empty` input '' in `sage_intacct__gl_batch._fivetran_deleted` (changed); input shrunk to the rows that show it
  - sage_intacct__general_ledger_by_period: row count: 6 -> 180
  - sage_intacct__general_ledger_by_period: row 1, date_year: '2026-01-01' -> '2021-01-01'
- **Rows added or lost.** If `_fivetran_deleted` repeats the value of another row ('FALSE'), in `sage_intacct__general_ledger_by_period`, the output has 60 rows instead of 2; a new row for 20000 appears.
  - case 004: `duplicate` input 'FALSE' in `sage_intacct__gl_batch._fivetran_deleted` (changed); input shrunk to the rows that show it
  - sage_intacct__general_ledger_by_period: row count: 6 -> 180
  - sage_intacct__general_ledger_by_period: row 1, date_year: '2026-01-01' -> '2021-01-01'
- **Rows added or lost.** If a `sage_intacct__gl_batch` row has an empty `_fivetran_synced`, in `sage_intacct__general_ledger_by_period`, the output has 180 rows instead of 6; a new row for 15030 appears.
  - case 006: `empty` input '' in `sage_intacct__gl_batch._fivetran_synced` (changed)
  - sage_intacct__general_ledger_by_period: row count: 6 -> 180
  - sage_intacct__general_ledger_by_period: row 1, date_year: '2026-01-01' -> '2021-01-01'
- **Rows added or lost.** If `_fivetran_synced` repeats the value of another row ('2023-05-09 17:03:22'), in `sage_intacct__general_ledger_by_period`, the output has 180 rows instead of 6; a new row for 15030 appears.
  - case 007: `duplicate` input '2023-05-09 17:03:22' in `sage_intacct__gl_batch._fivetran_synced` (changed)
  - sage_intacct__general_ledger_by_period: row count: 6 -> 180
  - sage_intacct__general_ledger_by_period: row 1, date_year: '2026-01-01' -> '2021-01-01'
- **Rows added or lost.** If a `sage_intacct__gl_batch` row has an empty `baselocation`, in `sage_intacct__general_ledger_by_period`, the output has 180 rows instead of 6; a new row for 15030 appears.
  - case 009: `empty` input '' in `sage_intacct__gl_batch.baselocation` (changed)
  - sage_intacct__general_ledger_by_period: row count: 6 -> 180
  - sage_intacct__general_ledger_by_period: row 1, date_year: '2026-01-01' -> '2021-01-01'
- **Rows added or lost.** If `baselocation` repeats the value of another row (''), in `sage_intacct__general_ledger_by_period`, the output has 180 rows instead of 6; a new row for 15030 appears.
  - case 010: `duplicate` input '' in `sage_intacct__gl_batch.baselocation` (changed)
  - sage_intacct__general_ledger_by_period: row count: 6 -> 180
  - sage_intacct__general_ledger_by_period: row 1, date_year: '2026-01-01' -> '2021-01-01'
- **Rows added or lost.** If a `sage_intacct__gl_batch` row has an empty `baselocation_no`, in `sage_intacct__general_ledger_by_period`, the output has 180 rows instead of 6; a new row for 15030 appears.
  - case 011: `empty` input '' in `sage_intacct__gl_batch.baselocation_no` (changed)
  - sage_intacct__general_ledger_by_period: row count: 6 -> 180
  - sage_intacct__general_ledger_by_period: row 1, date_year: '2026-01-01' -> '2021-01-01'

Proof ID `60037d81e5d2e754` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/sage_intacct@v0.5.0/out/integration_tests_dbt_project/proof.json`
