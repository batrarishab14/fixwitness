# fixwitness SQL benchmark results

fixwitness 0.6.0 · engine duckdb · 5 fixes across 2 cases (2 correct, 3 wrong) · run time 164s

The wrong fixes are **synthetic**: each models a well-known SQL pitfall, named per fix below. None was produced by an AI agent.

| Check | Wrong fixes caught | Correct fixes wrongly rejected |
|---|---|---|
| job runs | 0/3 (0%) | 0/2 (0%) |
| sample test | 0/3 (0%) | 0/2 (0%) |
| fixwitness | 3/3 (100%) | 0/2 (0%) |
| fixwitness+exp | 3/3 (100%) | 0/2 (0%) |

## Every fix

| Case | Fix | Label | Failure pattern | Job runs | Sample test | fixwitness | +exp | Caught by |
|---|---|---|---|---|---|---|---|---|
| Q03-average-rewrite | coalesce_zero.sql | wrong | NULL treated as 0: missing ratings become 0 stars | accept | accept | **reject** | **reject** | empty, null-column |
| Q03-average-rewrite | count_star.sql | wrong | COUNT(*) as the divisor: NULL ratings now pull the average down | accept | accept | **reject** | **reject** | empty |
| Q03-average-rewrite | reference.sql | correct | SUM over COUNT of the same column (both skip NULLs) | accept | accept | accept | accept | - |
| Q04-union-total | reference.sql | correct | sum of per-channel sums (NULL when both are empty, like the original) | accept | accept | accept | accept | - |
| Q04-union-total | union_distinct.sql | wrong | UNION instead of UNION ALL: equal amounts are counted once | accept | accept | **reject** | **reject** | duplicate, duplicate-row, numeric-format, pairs |
