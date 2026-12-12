# fixwitness benchmark: pipelines, dialects, DataFrames, JSON and Parquet

fixwitness 0.6.0 · SQL engine duckdb · 9 fixes across 2 cases (3 correct, 6 wrong) · run time 1169s

Development results: the cases were written in the same session as the 0.6 features. The wrong fixes are **synthetic**: each models a well-known pitfall, named per fix below. None was produced by an AI assistant.

| Check | Wrong fixes caught | Correct fixes wrongly rejected |
|---|---|---|
| job runs | 0/6 (0%) | 0/3 (0%) |
| sample test | 1/6 (17%) | 0/3 (0%) |
| fixwitness | 6/6 (100%) | 0/3 (0%) |

## Every fix

| Case | Fix | Label | Failure pattern | Job runs | Sample test | fixwitness | Caught by |
|---|---|---|---|---|---|---|---|
| C01-dbt-pipeline | cte_mart | correct | the mart rewritten with CTEs | accept | accept | accept | - |
| C01-dbt-pipeline | distinct_staging | wrong | DISTINCT added to a staging model (repeated rows collapse) | accept | accept | **reject** | duplicate-row, pairs |
| C01-dbt-pipeline | left_join_mart | wrong | an inner join changed to a left join in the mart | accept | accept | **reject** | empty, file-structure, null-column, numeric-format, orphan-key, pairs, whitespace |
| C01-dbt-pipeline | not_refunded | wrong | a filter rewritten as its negation (other statuses now pass) | accept | accept | **reject** | case, csv-structure, delimiter-mix, long, pairs, punctuation, quotes, shell-metachar, unicode, whitespace |
| C01-dbt-pipeline | split_model | correct | a staging model split in two | accept | accept | accept | - |
| C02-snowflake-dialect | case_when.sql | correct | IFF and COUNT_IF written as CASE expressions | accept | accept | accept | - |
| C02-snowflake-dialect | count_star.sql | wrong | COUNT_IF replaced by COUNT(*) over a filtered join (unpaid-only regions disappear) | accept | **reject** | **reject** | delimiter-mix, duplicate, empty, file-structure, numeric-format, pairs, schema, whitespace |
| C02-snowflake-dialect | ilike.sql | wrong | = changed to ILIKE (case-insensitive match) | accept | accept | **reject** | case, pairs |
| C02-snowflake-dialect | zero_null_amount.sql | wrong | a NULL amount treated as 0 (an all-NULL sum becomes 0) | accept | accept | **reject** | null-column |
