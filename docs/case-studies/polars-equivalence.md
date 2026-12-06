# Polars adapter: measured study on 10 before/after pairs

Adapter: `src/fixwitness/equiv/polars_adapter.py` (registered via `equiv/adapters`). Reproduce:
`PYTHONPATH=src python benchmark/polars_adapter/study.py` (polars 2.2.0, default generator, n=3).
Each pair is a before/after Polars function in `benchmark/polars_adapter/`; the checker is blind to
which pair is "really" different. Verdicts below are **verified** (copied from that command's output).

| Case | Change | Compare mode | Verdict | Minimal counterexample |
|---|---|---|---|---|
| null sort order | `sort("x")` -> `sort("x", nulls_last=True)` | ordered | caught | 2 rows: null row first vs last |
| null sort order | same | unordered | missed (by design) | row order ignored |
| integer division | `x // 2` -> `(x / 2).cast(Int64)` | unordered | caught | 1 row, x=-1: -1 vs 0 (floor vs truncate) |
| group-by order | `group_by` -> `group_by(maintain_order=True)` | ordered | caught | 2 rows, groups swapped |
| group-by order | same | unordered | pass (correct: same set of rows) | none |
| join semantics | `join(on="id")` -> `join(..., nulls_equal=True)` | unordered | caught | 1 row, null key: 0 vs 1 output rows |
| unique keep | `keep="first"` -> `keep="last"` | unordered | caught | 2 rows, same key |
| null filter | `x != 1` -> `x.ne_missing(1)` | unordered | caught | 1 row, null x: dropped vs kept |
| NaN vs null | `fill_null(0.0)` -> `fill_nan(0.0)` | unordered | caught | 1 row, NaN: NaN vs 0.0 |
| equivalent refactor | filter-then-group vs group-with-filter | unordered | pass (correct) | none |

Totals (verified): of 10 pairs, 8 are real behavior changes (incl. sort stability and the large threshold); 7 were caught
(nulls-last sort, int division, group order, join null keys, unique keep, null filter, NaN fill), 2 missed (below), 1 is an equivalent refactor that correctly passed.
Counting the two modes of the sort and group-order cases separately: 2 intentional non-catches in
unordered mode, because the core ignores row order unless asked (`--ordered`); both are caught when asked.

## Misses and limits (honest)

- **Sort stability** (`sort("id")` vs `sort("id", maintain_order=True)`, ordered): pass. Verified that
  the checker saw no difference; **inferred** that Polars' sort happens to be stable on inputs this
  small, so this is a real miss only on large or multi-threaded inputs, which the generator does not build.
- **Large-value thresholds** (`x > 2**40` vs `x > 2**41`): pass. Verified. Generated ints stop at 2**31-1,
  so a change that only matters above that is invisible. Passing a `sample` with real values would help.
- Order-only changes are invisible unless `ordered=True`; this is a documented core rule, not a bug.
- Pairs were written by us to probe known Polars semantics; they are not drawn from real-world PRs, so
  the catch rate says the adapter works on these semantics, not how often real changes are caught.
- Only one Polars version tested; cross-version behavior changes (the same code under two Polars versions)
  are not covered by this adapter.
