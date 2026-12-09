# Replay plan (option 1: inputs from integration_tests seeds, no hand-written inputs)

Written 9 Dec 2026 before any replay. Method decision from the card / coordinator note; reversible.

## Inventory (run 9 Dec, read-only clones, `git ls-tree`)

| repo | cases (of 66) | CSV seeds in integration_tests | replayable in principle |
|---|---|---|---|
| dbt-utils | 9 | 90 | yes |
| dbt-audit-helper | 6 | 24 | yes |
| dbt-codegen | 6 | 3 | partly |
| dbt-external-tables | 7 | 5 | partly |
| dbt_github | 1 | 15 | yes (1 case) |
| dbt-expectations | 10 | 0 | no (no seeds) |
| dbt-date | 7 | 0 | no |
| elementary | 10 | 0 (no integration_tests dir) | no |
| dbt-unit-testing | 10 | 0 | no |
| dbt_salesforce | 0 | 18 | (0 cases) |

Ceiling: about 29 of 66 cases. The other 37 have no seed inputs and need another input source.
Each dbt model needs ref() resolved to seed tables, and macros need the same shim as before.

## Stages

1. Shim: render each replayable case's old and new model/macro SQL with ref()/source() mapped
   to seed tables loaded into DuckDB. Coverage printed as replayable / total.
2. Run once, untuned, on replayable cases only. Each replayed case labelled untuned.
3. Report the table with the strict subset row and the coverage line.

## Not decided here

Replacing the 37 uncovered cases (for example, by drawing from repos with seeds) changes the
frozen list. That needs a new freeze and an owner decision; it is not done silently.

## Build status (9 Dec, after two passes of the automatic builder)

`replay/replay_frozen.py` parses the maintainer test call (ast) and maps ref() to seed CSVs.
Result on the 21 cases in dbt-utils, audit-helper and codegen: **0 replayable**. Failures
(`replay/build_status.json`): multi-line Jinja `{% set %}` blocks, missing macros in the
shim (`create_source_table`, `_get_audit_helper_namespaces`), Jinja syntax the parser rejects,
and DuckDB parse errors on rendered SQL. No verdicts were run; nothing was labelled.

Next: stop extending the shim. Replay through real dbt (dbt-core + dbt-duckdb, the repo's
`dbt` extra) so each test model is compiled by dbt itself at old and new commits with seeds
loaded by `dbt seed`. Inputs stay automatic. Coverage will be counted again after that.

## Real dbt attempt (9 Dec, dbt-core 1.11.17, dbt-duckdb 1.11.1)

`replay/dbt_replay.py`: git archive per side, Hub packages vendored from GitHub (hub.getdbt.com is
blocked here, so versions are not pinned), `dbt seed`, `dbt compile` of the maintainer test model.
Result: **0 of 21 cases compiled on both sides**. Causes (`replay/dbt_build_status.json`):
- 13 cases: no test model under integration_tests/models calls a changed macro (calls are in
  schema.yml tests or other folders), so they are excluded by the rule as written.
- 2019-2021 packages: dbt 1.11 raises a compilation error for `adapter_macro` (deprecated, now
  an error), so their old side cannot compile.
- Hub deps: vendoring works for the `local:` case; some packages still fail `dbt deps`.

Option for the owner: dbt-core 1.8.x, where `adapter_macro` is a warning, would cover more of the
2019-2024 cases. That changes the pinned version, so it needs a yes.
