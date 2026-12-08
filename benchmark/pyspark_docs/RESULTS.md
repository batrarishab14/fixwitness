# PySpark pairs from the Spark NULL-semantics page: results (one run, untuned)

`python benchmark/pyspark_docs/run.py`, pyspark 4.0.1, adapter defaults (3 generated inputs). Cases written by Claude (same author as the tool) before the run, from rules on https://spark.apache.org/docs/latest/sql-ref-null-semantics.html (read through a summarising fetch tool). Small, same-author set: a smoke measurement, not evidence of general accuracy.

- changes that alter results caught: 9/9
- pure refactors flagged (false alarms): 0/10

| Case | Expected | Verdict | Rule |
|---|---|---|---|
| D01 | DIFFERS | FAIL | comparison with NULL is NULL; WHERE drops it |
| D02 | DIFFERS | FAIL | x != 1 drops NULL rows; <=> keeps them |
| D03 | DIFFERS | FAIL | count(*) counts NULLs, count(col) skips them |
| D04 | DIFFERS | FAIL | max skips NULLs and is NULL on all-NULL input |
| D05 | DIFFERS | FAIL | default ORDER BY puts NULLs first |
| D06 | DIFFERS | FAIL | NOT IN with a NULL in the list returns nothing |
| D07 | DIFFERS | FAIL | coalesce returns the first non-NULL |
| D08 | DIFFERS | FAIL | count(col) skips NULLs per group |
| D09 | DIFFERS | FAIL | NULL <=> 5 is false, = is NULL |
| S01 | SAME | PASS | filter and where are the same |
| S02 | SAME | PASS | WHERE drops NULL-condition rows, so isNotNull is redundant |
| S03 | SAME | PASS | <=> is eqNullSafe |
| S04 | SAME | PASS | filter order does not change the result |
| S05 | SAME | PASS | count(*) equals count(1) |
| S06 | SAME | PASS | max is max |
| S07 | SAME | PASS | coalesce(x, NULL) is x |
| S08 | SAME | PASS | UNION is null-safe and deduplicates; DISTINCT treats NULLs as one value |
| S09 | SAME | PASS | isnull is isNull |
| S10 | SAME | PASS | default ORDER BY is NULLS FIRST |
