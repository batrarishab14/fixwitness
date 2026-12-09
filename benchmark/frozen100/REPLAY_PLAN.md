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
