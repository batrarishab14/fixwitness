# Quickstart: check a dbt model edit on jaffle-shop

Goal: edit one model of dbt's public jaffle-shop project and get a verdict, with no warehouse and no production data.
The output below is from fixwitness 0.6.0 (Python 3.13, fixwitness 0.6.0, duckdb 1.5.6 and sqlglot 30.8.0 from this repository's pins; output trimmed where marked `...`). Run times are for a small shared machine.

## 1. Install

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install "fixwitness-data[duckdb,dialects,dbt-render] @ git+https://github.com/batrarishab14/fixwitness"   # not on PyPI yet
fixwitness --version
```

```text
fixwitness 0.6.0
```

## 2. Get the project and make a git baseline

fixwitness compares your working tree with a git revision (the "original"), so the project must be a git repository.

```bash
git clone --depth 1 https://github.com/dbt-labs/jaffle-shop jaffle && cd jaffle
rm -rf .git && git init -q && git add -A && git commit -qm base
```

## 3. Make a correct edit (rename a CTE) and check it

```bash
sed -i "s/renamed/cleaned/g" models/staging/stg_customers.sql
fixwitness check models/staging/stg_customers.sql --out-dir /tmp/fw_right
```

```text
## fixwitness: PASS, confidence 90/100 (HIGH)
...
| Check | Result |
|---|---|
| Data unchanged | PASS: 131 of 131 comparable valid inputs give the same output |
...
fixwitness PASS:
  Same output as the base version on all 131 generated inputs, seed 1337.
  Not a formal proof: only the input kinds fixwitness generated were tested.
  Replay: fixwitness replay /tmp/fw_right/proof.json
```

Took 43 s. Exit code 0. Re-run the record: `fixwitness replay /tmp/fw_right/proof.json` prints

```text
REPRODUCED: proof b2b0ba7ea8469ca5 gives the same evidence (verdict PASS).
```

## 4. Make an edit that changes values and check it

```bash
git checkout -q models
sed -i "s/name as customer_name/trim(name) as customer_name/" models/staging/stg_customers.sql
fixwitness check models/staging/stg_customers.sql --out-dir /tmp/fw_wrong
```

```text
fixwitness REVIEW:
  Output differs from the base version on 7 of 131 generated inputs, seed 1337.
  Only on edge cases your sample data does not contain today.
  Replay: fixwitness replay /tmp/fw_wrong/proof.json
Report: /tmp/fw_wrong/report.html
```

The report lists the smallest inputs, for example:

```text
- Values change. If `name` has extra spaces ('  leading'), `customer_name` ... changes from '  leading' to 'leading'.
  - your data does not contain this case today: padded text in raw_customers.name
```

## 5. Read the verdict

| Verdict | Meaning | Exit code |
|---|---|---|
| PASS | Same output on every generated input. Not a proof. | 0 |
| REVIEW | Differs only on inputs your sample does not contain (here: padded names). Decide whether they can occur. | 0 |
| FAIL | Differs on your sample or on a kind of input your data has. The report shows the smallest input. | 1 |
| INCONCLUSIVE | Nothing could be compared (see the reason code). | 1 |

## Known limit on jaffle-shop (found while writing this page)

Models that call macros (`stg_orders` uses `cents_to_dollars` and `dbt.date_trunc`) need dbt itself. Without dbt installed the check says INCONCLUSIVE ("only ref(), source() and config() are supported"). With `dbt-core` and `dbt-duckdb` installed, the same check on `stg_orders` also ended INCONCLUSIVE here with `Binder Error: Catalog "fixwitness" does not exist!` (after removing `packages.yml`, because `dbt deps` could not download packages from this sandbox, and relaxing jaffle-shop's `require-dbt-version: ">=2.0.0"`). That run is not understood yet; treat macro-heavy models as unsupported until it is. The models in this quickstart use only `source()` and `ref()`.
