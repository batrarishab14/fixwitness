# Standalone check + FinOps acceptance spec (spec only, no implementation)

Written before the feature exists so the implementation is measured against it. 23 cases:
**10 bug pairs**, **10 valid-refactor controls**, **3 FinOps cases** (`WARN_FINOPS`).

| Group | Stack | IDs | Files |
|---|---|---|---|
| bugs | SQL | B01-B06 | `cases/<id>/old.sql`, `new.sql`; DDL `schemas/orders.sql` |
| bugs | pandas / Polars (function `f(df)`) | B07-B08 / B09-B10 | `old.py`, `new.py` |
| controls | SQL / pandas / Polars | C01-C05 / C06-C08 / C09-C10 | same |
| FinOps | SQL | F01-F03 | same, plus expected flag |

Target interface (not built): `fixwitness verify old.sql new.sql` and `fixwitness verify old.py new.py`, run in the PR 131 sandbox.
Today the runner calls the existing engine (`sqlequiv.check_equivalence`, `equiv.engine.verify_change`) directly.

## Gates encoded (owner, 10 Dec)
1. Standalone: >= 9 of the 10 bug pairs caught.
2. 0 of the 10 controls flagged (no difference and no FinOps flag).
3. FinOps: each of F01-F03 raises exactly its expected flag:
   - F01 `cartesian`: new plan contains DuckDB `EXPLAIN` `CROSS_PRODUCT` (output unchanged, so only the flag catches it)
   - F02 `fan_out`: > 2x row amplification on synthetic join keys (output unchanged, masked by COUNT(DISTINCT))
   - F03 `dropped_filter`: partition/date predicate removed, only with `--strict-finops` (output also differs)
4. No regression on `benchmark/BASELINE.md`: `scripts/check_benchmark_numbers.py` exits 0 (about 15 minutes).

FinOps contract (module absent today, so its tests skip; once it exists they are hard requirements):
```python
# src/fixwitness/finops.py
def check_finops(stack: str, old_text: str, new_text: str, schema: str | dict, strict: bool = False) -> set[str]:
    """subset of {"cartesian", "fan_out", "dropped_filter"}; dropped_filter only when strict=True"""
```
(`run_spec.py` currently calls it without `strict`; the implementer should add `strict=case.get("cli_flags")` when wiring it.)

## Run
```bash
pip install duckdb sqlglot pandas polars
python3 benchmark/standalone_spec/run_spec.py              # table + GATES line, exit 1 if not passing
python3 benchmark/standalone_spec/run_spec.py --baseline   # also the BASELINE.md check
python3 -m pytest tests/test_standalone_spec.py -q         # FIXWITNESS_SPEC_BASELINE=1 adds the baseline test
```

## Provenance and honesty
`manifest.json` records source and author per case. All 23 were written by Claude (Sonnet 5.5) for the owner on 10 Dec 2026:
same-author data, an acceptance suite, not an independent accuracy number. `benchmark/realrepo/holdout.csv` was not read.
Sources are documented behaviour or public docs, not mined commits.

## Status on 10 Dec (untuned, run once on current main engine, duckdb/sqlglot/pandas/polars latest at install)
See the PR description for the numbers; FinOps cases are not passing by construction (feature absent).
