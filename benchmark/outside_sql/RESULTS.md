# Outside .sql audit, results (2026-12-11, untuned, run once)

Cases: written by outside maintainers (real merged commits), selected by SELECTION_RULE.md (sha256 in SELECTION_RULE.sha256).
Tool: main 07dce5f (PR 137), py3.13, duckdb 1.5.6, sqlglot 30.40.0 (not the 30.8.0 of the earlier baseline).
Shortfall: rule asked for 8 repos; only 5 yielded qualifying single-file commits in the window
(bigquery-etl 33, dbt-project-evaluator 6, elementary 5, posthog 3, dbt-utils 3). gitlabhq, mattermost, metabase gave none.

| verdict | all 50 | plain SQL (24) | templated Jinja (26) |
|---|---|---|---|
| PASS | 0 | 0 | 0 |
| FAIL_DIVERGENCE | 0 | 0 | 0 |
| NEEDS_SCHEMA | 49 | 23 | 26 |
| UNSURE | 1 | 1 | 0 |
Runnable (PASS or FAIL_DIVERGENCE): 0/50 = 0%.

Blockers (plain): no table read (UDF/script/params) 9; column or alias resolution in CTE/struct/UNNEST 10;
unqualified column with several tables 4 (inference refuses to guess); dialect gate 1.
Blockers (templated): parser rejects {% / {{ 25; derived-table column 1.
Note: --emit-repro and verdicts came from `--json` field `status`; first parse used the wrong key and was re-parsed from the saved outputs, no rerun.
