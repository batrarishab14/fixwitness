## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If `name` is 'a; "b"', in `apple_store__subscription_report`, `event_renew` changes from 1 to 0 (and 3 more cells). |

Not checked: `.github/PULL_REQUEST_TEMPLATE/maintainer_pull_request_template.md` (documentation); `.gitignore` (not code); `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


`integration_tests`: commit `955784a174ea` (original) vs working tree (fix); changed: `.github/PULL_REQUEST_TEMPLATE/maintainer_pull_request_template.md`, `.github/workflows/auto-release.yml`, `.gitignore`, `CHANGELOG.md`, `dbt_project.yml` and 7 more. dbt project: changed `apple_store__subscription_report`; compared `apple_store__subscription_report`; SQL on warehouse; tables `app` (app.csv), `sales_subscription_summary` (sales_subscription_summary.csv), `sales_account` (sales_account.csv), `sales_subscription_events` (sales_subscription_events.csv), `apple_store_country_codes` (apple_store_country_codes.csv)

| Check | Result |
|---|---|
| Security | not checked (attack payloads turned off) |
| Data unchanged | FAIL: 0 of 587 comparable valid inputs give the same output |
| Needs review | 13 of 13 inputs in review categories (inputs that break your dbt tests (stg_apple_store__app: unique(app_id); stg_apple_store__sales_account: unique(account_id))) differ |

**Why:** the fix changes output on 587 valid inputs.

**What could go wrong:**

- **Numbers change.** If `name` is 'a; "b"', in `apple_store__subscription_report`, `event_renew` changes from 1 to 0 (and 3 more cells).
  - case 000: `delimiter-mix` input 'a; "b"' in `app.name` (changed)
  - apple_store__subscription_report: row 1, event_renew: '1' -> '0'
  - apple_store__subscription_report: row 6, event_renew: '1' -> '0'
- **Numbers change.** If `name` is '"a"; b', in `apple_store__subscription_report`, `event_renew` changes from 1 to 0 (and 3 more cells).
  - case 001: `delimiter-mix` input '"a"; b' in `app.name` (changed)
  - apple_store__subscription_report: row 1, event_renew: '1' -> '0'
  - apple_store__subscription_report: row 6, event_renew: '1' -> '0'
- **Numbers change.** If `name` is 'a;b;c', in `apple_store__subscription_report`, `event_renew` changes from 1 to 0 (and 3 more cells).
  - case 002: `delimiter-mix` input 'a;b;c' in `app.name` (changed)
  - apple_store__subscription_report: row 1, event_renew: '1' -> '0'
  - apple_store__subscription_report: row 6, event_renew: '1' -> '0'
- **Numbers change.** If `name` is 'a	 "b"', in `apple_store__subscription_report`, `event_renew` changes from 1 to 0 (and 3 more cells).
  - case 003: `delimiter-mix` input 'a\t "b"' in `app.name` (changed)
  - apple_store__subscription_report: row 1, event_renew: '1' -> '0'
  - apple_store__subscription_report: row 6, event_renew: '1' -> '0'
- **Numbers change.** If `name` is '"a"	 b', in `apple_store__subscription_report`, `event_renew` changes from 1 to 0 (and 3 more cells).
  - case 004: `delimiter-mix` input '"a"\t b' in `app.name` (changed)
  - apple_store__subscription_report: row 1, event_renew: '1' -> '0'
  - apple_store__subscription_report: row 6, event_renew: '1' -> '0'
- **Numbers change.** If `name` is 'a	b	c', in `apple_store__subscription_report`, `event_renew` changes from 1 to 0 (and 3 more cells).
  - case 005: `delimiter-mix` input 'a\tb\tc' in `app.name` (changed)
  - apple_store__subscription_report: row 1, event_renew: '1' -> '0'
  - apple_store__subscription_report: row 6, event_renew: '1' -> '0'
- **Numbers change.** If `name` is 'a| "b"', in `apple_store__subscription_report`, `event_renew` changes from 1 to 0 (and 3 more cells).
  - case 006: `delimiter-mix` input 'a| "b"' in `app.name` (changed)
  - apple_store__subscription_report: row 1, event_renew: '1' -> '0'
  - apple_store__subscription_report: row 6, event_renew: '1' -> '0'
- **Numbers change.** If `name` is '"a"| b', in `apple_store__subscription_report`, `event_renew` changes from 1 to 0 (and 3 more cells).
  - case 007: `delimiter-mix` input '"a"| b' in `app.name` (changed)
  - apple_store__subscription_report: row 1, event_renew: '1' -> '0'
  - apple_store__subscription_report: row 6, event_renew: '1' -> '0'

Proof ID `6709b3f624849cd3` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/apple_store@v0.3.2/out/integration_tests_dbt_project/proof.json`
