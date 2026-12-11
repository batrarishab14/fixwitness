# Gemini cases: label check and run 1 (untuned)

Cases: 49 written by **Gemini** (reasoning only, nothing run). Rebuild, label check, rule, runner: Claude Sonnet 5.5, 11 Dec 2026. Frozen before run: `MANIFEST_SHA256` = `7b62decb923cf5096af12710b0b692f988483307d3ed727eb6c89cd0cb414f05` (sha256 of `FROZEN.sha256`, 75 files).
Run: main `2df31c96`, py3.13, duckdb 1.5.6, sqlglot 30.8.0, once, untuned. Raw: `results_run1_2df31c96.csv`.

## Label check on plain DuckDB 1.5.6 (no fixwitness): `label_check/label_check_results.csv`
- standalone: 6 bugs confirmed on Gemini's witnesses, 11 controls consistent (500 random DBs each, no counterexample; not a proof), **1 WRONG witness: G-S03**.
  On Gemini's witness amount=1.05 both queries return 0.16, so the stated witness fails. The label "different" is in fact true: amount 3.00 gives 0.47 vs 0.46 (checked after the run on plain DuckDB). Excluded from scoring per the frozen rule, listed here, not edited.
- order: 10 order bugs confirmed on witnesses, 4 controls consistent, **2 AMBIGUOUS**: G-O16 (Gemini flagged it; ORDER BY dropped, new order unspecified; in DuckDB the new run returns insertion order) and G-O14 (outer query has no ORDER BY, rows equal, but DuckDB honours the inner ORDER BY so the sequence differs). Both excluded from scoring.
- finops: 15/15 labels hold on synthetic tables sized from Gemini's text (tables beyond the stated sizes are defined in `check_labels.py`). Note G-N06: plain DuckDB plans the scalar cross join as CROSS_PRODUCT, so a plan-only rule would false-alarm; Gemini's >=10,000-row condition does not.
- Total: 46 labels hold, 1 wrong witness, 2 ambiguous.

## Run 1 on main 2df31c96 (scored cases only, excluded cases listed)
Features on main at run time: **no ORDER_DIVERGENCE verdict, no finops module** (other threads have not landed them). Order measured with the engine's `ordered=True`; FinOps NOT_IMPLEMENTED. A second run after those land is a separate line.

| Group | Bugs caught | Controls false-alarmed | Excluded |
|---|---|---|---|
| standalone (schema given) | 6/6 | 0/11 | G-S03 |
| standalone (schema inferred, secondary) | 6/6 | 0/11 | G-S03 (unverified) |
| order (`ordered=True`) | 10/10 | 1/4 (G-O15) | G-O16, G-O14 |
| finops | NOT_IMPLEMENTED (0/9 flags, 0/6) | | none |

G-O15 false alarm: `order by id` vs `order by id, amount`. Gemini's reason holds only if id is unique; the schema declares no key, and the tool generates duplicate ids, so ties on id sort differently. The label depends on an assumption missing from the schema (kept as scored, not edited).
Same-author caveat does not apply (Gemini wrote the cases), but Gemini saw the earlier frozen formats and the standalone schema. 18+16 cases are small; the numbers are 6/6 and 10/10 on cases whose bugs are mostly one-line, so they say little about harder cases.
