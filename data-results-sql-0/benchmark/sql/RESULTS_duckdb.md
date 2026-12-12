# fixwitness SQL benchmark results

fixwitness 0.6.0 · engine duckdb · 7 fixes across 2 cases (2 correct, 5 wrong) · run time 647s

The wrong fixes are **synthetic**: each models a well-known SQL pitfall, named per fix below. None was produced by an AI agent.

| Check | Wrong fixes caught | Correct fixes wrongly rejected |
|---|---|---|
| job runs | 0/5 (0%) | 0/2 (0%) |
| sample test | 0/5 (0%) | 0/2 (0%) |
| fixwitness | 5/5 (100%) | 0/2 (0%) |
| fixwitness+exp | 5/5 (100%) | 0/2 (0%) |

## Every fix

| Case | Fix | Label | Failure pattern | Job runs | Sample test | fixwitness | +exp | Caught by |
|---|---|---|---|---|---|---|---|---|
| Q01-revenue-refactor | count_column.sql | wrong | COUNT(column) instead of COUNT(*): rows with a NULL amount stop being counted | accept | accept | **reject** | **reject** | empty, null-column |
| Q01-revenue-refactor | left_join.sql | wrong | join type changed: a LEFT JOIN keeps orders whose customer is missing | accept | accept | **reject** | **reject** | duplicate, empty, file-structure, null-column, numeric-format, orphan-key, pairs, whitespace |
| Q01-revenue-refactor | lower_status.sql | wrong | case-insensitive match added: 'PAID' and 'Paid' now count as paid | accept | accept | **reject** | **reject** | case, pairs |
| Q01-revenue-refactor | negated_filter.sql | wrong | filter rewritten as a negation: status <> 'refunded' admits every other status | accept | accept | **reject** | **reject** | case, csv-structure, delimiter-mix, long, pairs, punctuation, quotes, shell-metachar, unicode, whitespace |
| Q01-revenue-refactor | reference.sql | correct | the filter moved into a CTE; same joins and aggregates | accept | accept | accept | accept | - |
| Q02-not-exists-rewrite | not_in.sql | wrong | NOT IN with a subquery: one NULL in blocked.customer_id makes it return no rows | accept | accept | **reject** | **reject** | empty, null-column |
| Q02-not-exists-rewrite | reference.sql | correct | anti-join with LEFT JOIN ... IS NULL | accept | accept | accept | accept | - |
