# Selection rule (frozen before any fixwitness run)

Serves: Wave 1 Step 2 (.py pandas/Polars checks + pandas -> Polars migration check). Case set only; fixwitness has NOT been run on any case.

## Row A: outside (counts toward the outside scorecard)
Source: AsafShai/fantasyAverageWeb, the pandas -> Polars migration (PR 576 branch), commits `a9e42397` (model path) and `98fc339c` (app services), read-only clone at main-line commit 2782e19e.
Rule, applied mechanically by `tools/extract.py` + `tools/filt.py` + `tools/gen.py`, no hand picking:
1. Every top-level `def` (not test/conftest files) present in the same file before (`<commit>^`) and after (`<commit>`) with different source.
2. Self-contained: the function plus the module-level names it uses (transitively) extract to <= 60 lines per side and import only numpy/pandas/polars/stdlib/typing/scipy (no `app.*`, no I/O).
3. A parameter annotated DataFrame or Series on both sides, and both extracted files import cleanly.
4. Old side mentions pandas, new side mentions polars.
Result: 16 pairs, all kept (tools/ext.txt = 25 after rules 1-2, tools/keep.txt = 16 after rule 3; rule 4 removed none).
Label: EQUIVALENT_CLAIMED. Source of label: the maintainer's commit message of 98fc339c ("all 402 endpoint responses ... and all 24 DB tables are identical to the pandas build, no tolerated float differences"). Caveats, stated up front: (a) it is a claim for the whole migration, not a per-function proof; (b) the migration commits are co-authored by Claude, so this is a machine rewrite checked by the maintainer's golden harness, which is the scope we want, but the label is "no divergence known", so a fixwitness DIVERGENCE here is a finding to adjudicate, not an automatic miss; (c) all 16 come from one repo, so they are not independent samples; (d) some return types change (pd.Series -> np.ndarray, pd.DataFrame -> pl.DataFrame), a comparator must normalise.

## Row B: mutation (labelled by us; does NOT count toward the outside scorecard)
Real public pandas functions (fantasyAverageWeb pre-migration; gpureports open_cap_user_jobs.py at 823cb89) with one text edit from four operators: index reset drift, NaN vs null propagation, groupby/sort order, join key collision. An edit is kept only if a hand-written probe input shows the outputs differ (run with plain pandas, not fixwitness). Edits that did not diverge on the probe were dropped, not repaired: GS1 (groupby sort=False, pivot re-sorts), GS3 (extra sort_values, input already ordered), JK2 (outer join crashes the original on the probe).
Kept: 11 (index reset 4, NaN/null 4, sort order 1, join key 2). Shortfall: no real groupby-order case (0 of 3 planned); sort order has 1 (nlargest tie order, not groupby).

## Row C: controls (true refactors, labelled by us)
10 edits (rename, `.loc`, method chaining, equivalent spelling) on the same bases, each shown equal on the same hand probes. Same-author label.

## Not done / shortfalls
- Outside cases with a maintainer-labelled real divergence: 0. Searched GitHub (commit and issue search, 12 queries, plus 4 read-only clones: decoy-engine, gpureports, ml-sandbox, fantasyAverageWeb). Hits were notebooks, solo repos and deps bumps. gpureports has a documented parity test (commit 793cf752) with one intentional difference but its functions are 1,500 lines with HTCondor schemas, not extractable. Not filled with invented cases.
- Rule 4 of the project forbids calling any of this "found bugs": nothing was duplicate-checked because nothing was run.
- Case labels were not read from holdout.csv; no holdout rows used.
