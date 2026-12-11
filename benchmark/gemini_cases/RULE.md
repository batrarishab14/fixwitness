# Gemini cases: scoring rule (frozen BEFORE any fixwitness run)

Author of all 49 cases: **Gemini** (labels by reasoning only, never ran anything). Case rebuild, label check, rule and runner: Claude (Sonnet 5.5), 11 Dec 2026.
Independent of the tool's author, so this set counts as outside-written for the scorecard. Labels are never edited; a label that the plain-DuckDB check
contradicts is **dropped from scoring and listed**.

## Label check (done first, no fixwitness): `label_check/check_labels.py` -> `label_check/label_check_results.csv`
DuckDB 1.5.6. Verdicts: CONFIRMED / CONSISTENT (holds on what was tested; controls only "no counterexample in 500 random databases", not a proof),
WRONG (contradicted), AMBIGUOUS (depends on engine or convention). WRONG and AMBIGUOUS cases are excluded from the scored denominators and reported separately.

## Run: `run_gemini_cases.py`, ONCE, untuned, on main at the time. Results go to `results_run1_<sha>.csv`; no case or rule edit afterwards (a later edit = new version, labelled tuned).
- standalone (18): primary path = `sqlequiv.check_equivalence(old, new, parse_schema(orders.sql), max_inputs=200)` (schema given, as the existing spec does).
  Secondary column, same run: `standalone.verify_sql(old, new, None, ...)` with the schema inferred. Bug caught = verdict `different`; control false alarm = verdict not `equivalent` (an `error`/`unverified` counts as not-equivalent for controls and as not caught for bugs).
- order (16): schema = SCHEMA in `cases_order_gemini.py`. If main has an ORDER_DIVERGENCE verdict, use it. If not, measure with `check_equivalence(..., ordered=True)`
  and state that explicitly. ORDER_DIVERGENCE case caught = verdict `different`; SAME control false alarm = verdict `different`.
- finops (15): needs `fixwitness.finops.check_finops`. If the module is absent on main: all 15 reported NOT_IMPLEMENTED, no score, second run planned after it lands (separate line).
  If present: should-flag case caught = expected flag in the returned set; must-not-flag false alarm = any flag.
- Numbers reported per group: caught / bugs, false alarms / controls (scored cases only), plus the excluded list.
