# Pipeline and schema/config change cases

`python benchmark/pipeline_changes/run.py` -> `results.csv`, `results.txt` (needs sqlglot).

16 cases (10 expected different, 6 controls) for `fixwitness.pipeline.analyze` (`fixwitness pipeline-diff`): multi-model
changes, renamed/removed/retyped columns, a reader of a removed column, removed model with readers, project-wide schema
rename, seed change, contract change, materialization and incremental settings, and controls (comment edits, tags/meta,
new unused model, column order, `select *`, Python model).

**Who wrote them:** Claude (Sonnet 5.5), from patterns in public dbt documentation, migration guides and project changelogs
(each named in `pipeline_cases.py` as `source`), before the first run. The manifests are hand-built minimal dicts, so this measures
the rules, not real dbt output. The author also wrote the rules: same-author caveat, not an independent accuracy number.

**Result (first run with sqlglot installed, untuned, one run, 8 Dec 2026):** caught 10/10, 0/6 false alarms, 16/16 cases
fully correct (verdict, required finding kinds, no forbidden kinds, not-checked notes). One bug in the reader-column
check (`tables == 1`) was fixed before this run, found by reading the code, not by the cases.

**What this does not show:** real `manifest.json` files from real projects (an end-to-end check on a tiny dbt project
works, but is a demo), wide `select *` projects (reported as "columns not known", never guessed), Python models (listed
as not checked), and anything that only shows in warehouse data.
