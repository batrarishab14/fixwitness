# REPORT 3: duckdb var_pop / stddev_pop single NaN -> DO NOT FILE (already reported)

Found 2026-12-06: duckdb/duckdb **#28329** "var_pop / stddev_pop of a single NaN or infinity return 0.0 instead of NaN", opened 2026-11-03 by another user (AlexanderNenninger), state open, label `reproduced`, 1 comment. Still reproduces on duckdb 2.0.1 (latest PyPI). A new issue would be closed as a duplicate.

## Optional, only worthwhile new info: a sibling
`regr_syy(y, x)` with a single NaN/inf y returns 0.0 (two such rows give NaN), the same one-row shortcut:
```sql
select regr_syy(x, 1.0) from (values ('nan'::double)) t(x);                       -- 0.0, expected nan
select regr_syy(x, 1.0) from (values ('nan'::double),('nan'::double)) t(x);      -- nan
```
I could not read #28329's body fully or its comment (fetch rate limited), so check whether regr_syy is already mentioned before commenting. If not, one short comment on #28329 with the SQL above (add `regr_syy`, duckdb 2.0.1) is the useful action. Comment link: https://github.com/duckdb/duckdb/issues/28329 (box at bottom, "Comment").
