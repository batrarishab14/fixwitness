## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If `accounttitle` is 'a; "b"', in `sage_intacct__general_ledger_by_period`, the output has 180 rows instead of 6; a new row for 15030 appears. |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 255 valid inputs.**

For example: If `accounttitle` is 'a; "b"', in `sage_intacct__general_ledger_by_period`, the output has 180 rows instead of 6; a new row for 15030 appears.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/sage_intacct@v0.5.0/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `b77ddf2c9d56` (original) vs working tree (fix); changed: `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json` and 7 more. dbt project: changed `int_sage_intacct__general_ledger_date_spine`; compared `sage_intacct__balance_sheet`, `sage_intacct__general_ledger_by_period`, `sage_intacct__profit_and_loss`; SQL on warehouse; tables `sage_intacct__gl_detail` (sage_intacct__gl_detail.csv), `sage_intacct__gl_account` (sage_intacct__gl_account.csv), `sage_intacct__gl_batch` (sage_intacct__gl_batch.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 255 comparable valid inputs give the same output |
| Needs review | 53 of 53 inputs in review categories () differ |

**What could go wrong:**

- **Rows added or lost.** If `accounttitle` is 'a; "b"', in `sage_intacct__general_ledger_by_period`, the output has 180 rows instead of 6; a new row for 15030 appears.
  - case 000: `delimiter-mix` input 'a; "b"' in `sage_intacct__gl_detail.accounttitle` (changed)
  - sage_intacct__general_ledger_by_period: row count: 6 -> 180
  - sage_intacct__general_ledger_by_period: row 1, date_year: '2026-01-01' -> '2021-01-01'
- **Rows added or lost.** If `bookid` is 'a; "b"', in `sage_intacct__general_ledger_by_period`, the output has 180 rows instead of 6; a new row for 15030 appears.
  - case 001: `delimiter-mix` input 'a; "b"' in `sage_intacct__gl_detail.bookid` (changed)
  - sage_intacct__general_ledger_by_period: row count: 6 -> 180
  - sage_intacct__general_ledger_by_period: row 1, date_year: '2026-01-01' -> '2021-01-01'
- **Rows added or lost.** If `entry_state` is 'a; "b"', in `sage_intacct__general_ledger_by_period`, the output has 180 rows instead of 6; a new row for 15030 appears.
  - case 002: `delimiter-mix` input 'a; "b"' in `sage_intacct__gl_detail.entry_state` (changed)
  - sage_intacct__general_ledger_by_period: row count: 6 -> 180
  - sage_intacct__general_ledger_by_period: row 1, date_year: '2026-01-01' -> '2021-01-01'
- **Rows added or lost.** If two `sage_intacct__gl_detail` rows of the same group have `recordno` = 'GA/oILgpDw/6ay94J1jgLA==' and 'GA/OILGPDW/6AY94J1JGLA==', in `sage_intacct__general_ledger_by_period`, the output has 60 rows instead of 2; a new row for 20000 appears.
  - case 005: `pairs` input 'GA/oILgpDw/6ay94J1jgLA== | GA/OILGPDW/6AY94J1JGLA==' in `sage_intacct__gl_detail.recordno` (changed); input shrunk to the rows that show it
  - sage_intacct__general_ledger_by_period: row count: 4 -> 120
  - sage_intacct__general_ledger_by_period: row 1, date_year: '2026-01-01' -> '2021-01-01'
- **Rows added or lost.** If `accountno` is the number 0, in `sage_intacct__general_ledger_by_period`, the output has 180 rows instead of 6; a new row for 0 appears.
  - case 006: `numeric-format` input '0' in `sage_intacct__gl_detail.accountno` (changed)
  - sage_intacct__general_ledger_by_period: row count: 6 -> 180
  - sage_intacct__general_ledger_by_period: row 1, date_year: '2026-01-01' -> '2021-01-01'
- **Rows added or lost.** If `accountno` has extra spaces (' 42 '), in `sage_intacct__general_ledger_by_period`, the output has 180 rows instead of 6; a new row for 15030 appears.
  - case 007: `whitespace` input ' 42 ' in `sage_intacct__gl_detail.accountno` (changed)
  - sage_intacct__general_ledger_by_period: row count: 6 -> 180
  - sage_intacct__general_ledger_by_period: row 1, date_year: '2026-01-01' -> '2021-01-01'
- **Rows added or lost.** If a `sage_intacct__gl_detail` row has an empty `accountno`, in `sage_intacct__general_ledger_by_period`, the output has 180 rows instead of 6.
  - case 008: `empty` input '' in `sage_intacct__gl_detail.accountno` (changed)
  - sage_intacct__general_ledger_by_period: row count: 6 -> 180
  - sage_intacct__general_ledger_by_period: row 1, date_year: '2026-01-01' -> '2021-01-01'
- **Rows added or lost.** If `accountno` repeats the value of another row (15030), in `sage_intacct__general_ledger_by_period`, the output has 180 rows instead of 6; a new row for 15030 appears.
  - case 009: `duplicate` input '15030' in `sage_intacct__gl_detail.accountno` (changed)
  - sage_intacct__general_ledger_by_period: row count: 6 -> 180
  - sage_intacct__general_ledger_by_period: row 1, date_year: '2026-01-01' -> '2021-01-01'

Proof ID `ee789cc835ae7a1d` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/sage_intacct@v0.5.0/out/integration_tests_dbt_project/proof.json`
