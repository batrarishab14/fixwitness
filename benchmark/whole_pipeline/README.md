# Whole-pipeline edit cases (check_edits)

`python benchmark/whole_pipeline/run.py` -> `results.csv`, `results.txt` (needs duckdb and sqlglot).

18 multi-file scenarios (14 expected to change output, 4 controls) for `fixwitness check-edits`, compared with the
baseline of running `check_edit` on each changed file alone (what an agent could do before this command).

**Who wrote them:** Claude (Sonnet 5.5), from change patterns in public dbt documentation and style guides, before the first
run. Same author as the tool, small hand-made SQL, not real project history: this is a check that the machinery works, not an
independent accuracy number.

**First run (untuned, one run, 8 Dec 2026)** - `results_first_run.txt`: caught 13/14, controls clean 3/4; per-model verdicts
exact on 17/18; per-file baseline caught 8/14, controls clean 4/4. The baseline cannot see a change that reaches a reader
(W03, W09, W10, W13 as an edited reader, W18) and is blind to joint edits.

Two misses on that run:
- W08 (staging adds a one-row-per-id dedupe): missed by both, because the generated inputs rarely repeat an id. Known generator limit, not fixed here.
- W17 (control, a new unused model): reported UNVERIFIED because a new file has no old version. That was a bug in the new command
  (new files must not be targets). Fixed after seeing it, so the second run below is **tuned on this one case**.

**After fixes (tuned on set A, 8 Dec)** - `results.txt`: caught 13/14, controls clean 4/4, per-model exact 17/18. Fixes made after
seeing set A: new files are not targets (W17); a result that depended on the Python hash seed (table order) now sorts tables; join
keys are now traced through subqueries/CTEs so fan-out inputs are generated for combined queries (W03 was caught or missed by luck).

**Set B, fresh, untuned, one run (8 Dec)** - `cases_b.py`, `results_b.txt`: 27 scenarios (15 change output, 12 controls) written by Claude
after the fixes and before the run (same-author caveat). Caught 15/15; controls clean 11/12; per-model verdicts exact 26/27;
per-file `check_edit` baseline caught 8/15, controls 11/12. The one false alarm (B23, select list reordered in staging) is a
labelling question: column order is part of the output and the tool says DIFFERS; it is counted as a false alarm here, not relabelled.

**W08 (dedupe on id), tuned fix:** the generated inputs rarely repeat an id, so W08 was missed. The generator now appends one key-collision input per table (first column repeated with other values), after the random inputs. Tuned on set A, after seeing W08 (set A: 14/14 caught, 18/18 per model, `results.txt`). Set B re-run: unchanged, 15/15, 11/12, 26/27.

**Not shown:** dbt Jinja projects (compile first, or use pipeline-diff on manifests), pandas pipelines across files (each .py
file is checked alone), models with the same file name in two folders (reported as not checked), warehouse-only behaviour.

**Rerun after the two fixes found on real dbt SQL (see `../real_pipeline/README.md`): default DuckDB dialect for combined queries,
CTE-scoping fix.** Set A 13/14 and 4/4 controls, set B 15/15 and 11/12: unchanged, no regressions.
