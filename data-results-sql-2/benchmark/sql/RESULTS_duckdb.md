# fixwitness SQL benchmark results

fixwitness 0.6.0 · engine duckdb · 5 fixes across 2 cases (2 correct, 3 wrong) · run time 1090s

The wrong fixes are **synthetic**: each models a well-known SQL pitfall, named per fix below. None was produced by an AI agent.

| Check | Wrong fixes caught | Correct fixes wrongly rejected |
|---|---|---|
| job runs | 0/3 (0%) | 0/2 (0%) |
| sample test | 0/3 (0%) | 0/2 (0%) |
| fixwitness | 2/3 (67%) | 0/2 (0%) |
| fixwitness+exp | 3/3 (100%) | 0/2 (0%) |

## Every fix

| Case | Fix | Label | Failure pattern | Job runs | Sample test | fixwitness | +exp | Caught by |
|---|---|---|---|---|---|---|---|---|
| Q05-exists-to-join | inner_join.sql | wrong | join fan-out: a customer with two addresses doubles their orders | accept | accept | **reject** | **reject** | duplicate, duplicate-row, numeric-format, pairs |
| Q05-exists-to-join | reference.sql | correct | semi-join written as IN (no fan-out) | accept | accept | accept | accept | - |
| Q06-incident-duplicate-customers | dedupe_left_join.sql | wrong | de-duplicates customers but also switches to a LEFT JOIN | accept | accept | **reject** | **reject** | empty, file-structure, null-column, numeric-format, orphan-key, whitespace |
| Q06-incident-duplicate-customers | distinct_orders.sql | wrong | de-duplicates the wrong table: orders instead of customers | accept | accept | accept | **reject** | - |
| Q06-incident-duplicate-customers | reference.sql | correct | one row per customer before the join | accept | accept | accept | accept | - |
