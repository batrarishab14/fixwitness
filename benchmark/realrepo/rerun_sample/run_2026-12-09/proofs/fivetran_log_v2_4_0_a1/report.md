## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | On the sample as given, in `fivetran_platform__audit_table`, the output has 12 rows instead of 16; the row for 'this_connection' is missing. |

Not checked: `.buildkite/scripts/run_models.sh` (CI configuration); `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 213 valid inputs.**

For example: On the sample as given, in `fivetran_platform__audit_table`, the output has 12 rows instead of 16; the row for 'this_connection' is missing.

Reproduce it: `fixwitness replay /tmp/rr/out/run1/runs/fivetran_log_v2_4_0_a1/out/integration_tests_dbt_project/proof.json`

Reason code: `SAMPLE_DIFFERS`

Coverage: not exercisable with this data: no input reaches what the change touched ('updated'), so identical output proves nothing about it; add rows that have it

`integration_tests`: commit `be3f8991217e` (original) vs working tree (fix); changed: `.buildkite/scripts/run_models.sh`, `.quickstart/quickstart.yml`, `CHANGELOG.md`, `README.md`, `dbt_project.yml` and 6 more. dbt project: changed `fivetran_platform__audit_table`; compared `fivetran_platform__audit_table`; SQL on warehouse; tables `destination` (destination.csv), `log` (log.csv), `connection` (connection.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 77 of 290 comparable valid inputs give the same output |
| Needs review | 12 of 12 inputs in review categories () differ |

**What could go wrong:**

- **Rows added or lost.** On the sample as given, in `fivetran_platform__audit_table`, the output has 12 rows instead of 16; the row for 'this_connection' is missing.
  - case 000: `file-structure` input '<sample as given>' in `destination` (changed)
  - fivetran_platform__audit_table: row count: 16 -> 12
  - fivetran_platform__audit_table: row 1, write_to_table_end: '2021-12-09T14:26:51.703000' -> '2021-12-09T14:26:52.242000'
  - the same change on 3 more input(s): case 003 (a; "b"), case 004 (a; "b"), case 006 ("a"; b)
- **Rows added or lost.** If the input has another column layout (<extra column at the end>), in `fivetran_platform__audit_table`, the output has 1 row instead of 0; a new row for 'this_connection' appears.
  - case 001: `schema` input '<extra column at the end>' in `destination` (changed); input shrunk to the rows that show it
  - fivetran_platform__audit_table: row count: 16 -> 12
  - fivetran_platform__audit_table: row 1, write_to_table_end: '2021-12-09T14:26:51.703000' -> '2021-12-09T14:26:52.242000'
- **Rows added or lost.** If `id` is 'a; "b"', in `fivetran_platform__audit_table`, the output has 6 rows instead of 8; the row for 'this_connection' is missing.
  - case 002: `delimiter-mix` input 'a; "b"' in `destination.id` (changed)
  - fivetran_platform__audit_table: row count: 8 -> 6
  - fivetran_platform__audit_table: row 1, write_to_table_end: '2021-12-09T14:26:51.703000' -> '2021-12-09T14:26:52.242000'
  - the same change on 2 more input(s): case 005 ("a"; b), case 007 (a;b;c)

Proof ID `5c43d24ea1e6de6f` · re-check with `fixwitness replay /tmp/rr/out/run1/runs/fivetran_log_v2_4_0_a1/out/integration_tests_dbt_project/proof.json`
