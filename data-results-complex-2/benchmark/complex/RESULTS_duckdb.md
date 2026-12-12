# fixwitness benchmark: pipelines, dialects, DataFrames, JSON and Parquet

fixwitness 0.6.0 · SQL engine duckdb · 9 fixes across 2 cases (2 correct, 7 wrong) · run time 222s

Development results: the cases were written in the same session as the 0.6 features. The wrong fixes are **synthetic**: each models a well-known pitfall, named per fix below. None was produced by an AI assistant.

| Check | Wrong fixes caught | Correct fixes wrongly rejected |
|---|---|---|
| job runs | 0/7 (0%) | 0/2 (0%) |
| sample test | 0/7 (0%) | 0/2 (0%) |
| fixwitness | 7/7 (100%) | 0/2 (0%) |

## Every fix

| Case | Fix | Label | Failure pattern | Job runs | Sample test | fixwitness | Caught by |
|---|---|---|---|---|---|---|---|
| C05-jsonl-events | float_amount.py | wrong | float() around each amount (large integers lose precision) | accept | accept | **reject** | numeric-format, pairs |
| C05-jsonl-events | generator.py | correct | a defaultdict and a generator | accept | accept | accept | - |
| C05-jsonl-events | lower_status.py | wrong | a case-insensitive status match | accept | accept | **reject** | case, pairs |
| C05-jsonl-events | round_each.py | wrong | each amount rounded before summing instead of the total | accept | accept | **reject** | pairs |
| C05-jsonl-events | strict_key.py | wrong | e.get('status') replaced by e['status'] (a record without the key now fails) | accept | accept | **reject** | missing-key |
| C06-parquet-orders | fill_null.py | wrong | missing amounts written as 0 | accept | accept | **reject** | empty, null-column, schema |
| C06-parquet-orders | int32_ids.py | wrong | order_id narrowed to int32 (large ids overflow) | accept | accept | **reject** | schema |
| C06-parquet-orders | lower.py | wrong | a case-insensitive status match | accept | accept | **reject** | case, pairs |
| C06-parquet-orders | pylist.py | correct | rows filtered in Python and written with the same schema | accept | accept | accept | - |
