# Step 3 measurement prep: dbt compile reach + frozen order / downstream-impact cases

Serves: Wave 1, Step 3 (ORDER_DIVERGENCE verdict + downstream dbt impact). **Measurement only: no new check features, fixwitness has not
been run on any case here.** Built by Claude Sonnet 5.5, 11 Dec 2026.

## Plan (written first)
1. Compile precheck on >= 10 public dbt projects from 2024 or later, pinned dbt-core + dbt-duckdb, own seeds, DuckDB. Pass line 8/10.
2. Write and freeze (sha256) before any run: >= 15 order-only differences, >= 15 AI-style upstream edits that silently break a downstream model,
   10 safe controls. Report shortfalls, do not fill them. State who wrote each case.
3. Open a draft PR; no run of the tool.

## Review of the plan (what could mislead, and what was done)
- Same-author risk: all cases are written by Claude, the tool's author, so they say nothing about outside accuracy. Labelled on every file; a
  frozen outside-written set remains to be built (mine real reverts / issues) before any number is quoted as accuracy.
- "Order-only" label ambiguity: O16 (ORDER BY dropped) makes the new order implementation-defined; flagged `determinism=ambiguous`. Counted but listable separately.
- Order controls: 6 added (OC01-OC06) so a false-alarm rate for ORDER_DIVERGENCE exists. This is 6 cases beyond the ask.
- Validity: every old/new query was checked to parse and bind on empty DuckDB tables (a lint, not a fixwitness run). No result values were looked at.
- Compile precheck selection could be cherry-picked: rule is stated in `precheck/RESULTS.md`, all 12 results reported, nothing skipped.
- Network limit: hub.getdbt.com is blocked here, so hub-package projects fail at `deps`. Reported as such, not worked around.

## Contents
- `precheck/` : driver, raw results, `RESULTS.md` (**7/12 compile, 1/12 run end to end, pass line missed**).
- `cases_order.py` : 16 order-only (O01-O16) + 6 controls (OC01-OC06), single-query old/new.
- `cases_downstream.py` : 15 breaking upstream edits (D01-D15) + 10 controls (DC01-DC10), multi-file check_edits format (same as `benchmark/whole_pipeline`).
- `FROZEN.sha256` : hashes of the case files and the combined hash `MANIFEST_SHA256`. Any edit after freezing must be a new version, not an overwrite.

No shortfall: counts meet the minimums (16>=15, 15>=15, 10 controls).
