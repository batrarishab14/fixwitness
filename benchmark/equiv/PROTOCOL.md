# Equivalence benchmark: frozen protocol

Committed before any result was produced. If this file changes after results exist, the change is listed under "Amendments" with the reason.

## Question
On small SQL and pandas changes with a known answer, how often does `fixwitness`' equivalence check give the right verdict, and how does that compare with two cheap baselines?

## Cases
- Written by the tool's author, so the labels are by construction, not independent. Every case has an `expected` label (`equivalent` or `different`) and a `kind`, both fixed in `cases_sql.py` (and `cases_pandas.py`) before the first run.
- Kinds: `rewrite` (an equivalent rewrite, expected `equivalent`), `subtle` (a plausible rewrite that changes behaviour, expected `different`), `port-ok` and `port-bug` (a dialect port that is correct or has a known bug).
- A case that cannot run (parse or translation error) counts as a **miss** for a `different` case and as a **false alarm** for an `equivalent` case. Nothing is dropped.

## Procedure
- SQL: `fixwitness.sqlequiv.check_equivalence(old, new, schema, old_dialect, new_dialect, max_inputs=200, seed=1337, ordered=False)`. One run per case, default settings, no tuning after seeing results.
- pandas: the pandas adapter through `fixwitness.equiv.driver.check`, default settings (added in a later commit, with the same freezing rule).
- Result per case: verdict `equivalent` / `different` / `error`.

## Baselines (author-implemented stand-ins, not third-party tools)
- **B1 sample output**: run old and new on one fixed "typical rows" input (4 rows with no NULLs, no duplicates; the first input fixwitness generates) and compare outputs. This is what a regression test on a sample does.
- **B2 reconciliation**: on the same input, compare only row count and the sum of every numeric column. This is what a migration "row counts and totals match" check does.
- No third-party tool (for example a data-diff product) was run; those need two live databases and were not set up.

## Metrics
- Hit rate on `different` cases (verdict `different`).
- False-alarm rate on `equivalent` cases (verdict `different` or `error`).
- Misses are listed one by one with the reason, in `RESULTS.md`.

## Not claimed
No claim about real-world bug rates, real warehouses (SQL runs on DuckDB after sqlglot translation), or proof of equivalence: `equivalent` means no difference on the generated inputs.

## Disclosure
A dry run of the SQL cases was done once before this commit, to check the runner works. No case, label or setting was changed after seeing it, so case P06 (whose `row_number()` ties are arbitrary, making both sides non-deterministic) stays as written and is scored as it comes out.

## Amendments
- **6 Dec 2026, after the first results.** (1) P06 relabelled `equivalent` -> `different`. The first run's counterexample shows the cause is not row-number ties: Snowflake sorts NULLs last on ascending order and BigQuery sorts them first, so `qualify ... order by id` picks a different row when `id` is NULL. The tool was right and the label was wrong. (2) Added P11-P13, three equivalent ports (explicit NULL order, `div()`, `lower()`), written after seeing the results and after adding dialect semantics (integer division, case-insensitive collation for MySQL and SQL Server) to the tool, to check that those changes cause no false alarms. (3) The baselines B1 and B2 keep translation-only behaviour (`semantics.ENABLED = False`), so they are unchanged. Counts before and after the amendment are both in RESULTS.md.
