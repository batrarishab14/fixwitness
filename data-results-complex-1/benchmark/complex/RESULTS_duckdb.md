# fixwitness benchmark: pipelines, dialects, DataFrames, JSON and Parquet

fixwitness 0.6.0 · SQL engine duckdb · 10 fixes across 2 cases (3 correct, 7 wrong) · run time 202s

Development results: the cases were written in the same session as the 0.6 features. The wrong fixes are **synthetic**: each models a well-known pitfall, named per fix below. None was produced by an AI assistant.

| Check | Wrong fixes caught | Correct fixes wrongly rejected |
|---|---|---|
| job runs | 0/7 (0%) | 0/3 (0%) |
| sample test | 0/7 (0%) | 0/3 (0%) |
| fixwitness | 7/7 (100%) | 0/3 (0%) |

## Every fix

| Case | Fix | Label | Failure pattern | Job runs | Sample test | fixwitness | Caught by |
|---|---|---|---|---|---|---|---|
| C03-pandas-revenue | count_amount.py | wrong | size() replaced by count() of a column with missing values | accept | accept | **reject** | empty, null-column |
| C03-pandas-revenue | drop_duplicates.py | wrong | drop_duplicates() added (repeated rows collapse) | accept | accept | **reject** | duplicate-row, pairs |
| C03-pandas-revenue | dropna.py | wrong | dropna() on the whole frame (rows with any missing value are lost) | accept | accept | **reject** | empty, null-column |
| C03-pandas-revenue | left_merge.py | correct | a left merge: orders without a customer get no region, and groupby drops missing keys | accept | accept | accept | - |
| C03-pandas-revenue | query_merge.py | correct | filter with query(), merge the other way round, aggregate in two steps | accept | accept | accept | - |
| C03-pandas-revenue | str_lower.py | wrong | a case-insensitive status match | accept | accept | **reject** | case, pairs |
| C04-pandas-to-polars | polars_count.py | wrong | pl.col(...).count() counts non-null values, not rows | accept | accept | **reject** | empty, null-column |
| C04-pandas-to-polars | polars_len.py | correct | filter, join (null keys match, as in pandas) and group_by with pl.len() | accept | accept | accept | - |
| C04-pandas-to-polars | polars_lower.py | wrong | a case-insensitive status match | accept | accept | **reject** | case |
| C04-pandas-to-polars | polars_null_group.py | wrong | polars keeps the null group that pandas groupby drops | accept | accept | **reject** | null-column |
