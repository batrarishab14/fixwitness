# Blind label review: Spark, Postgres, MySQL dialect sets

Reviewer: independent harness (`review_harness.py`, sqlglot 30.8.0 transpile to DuckDB 1.5.6, Python 3.13).
Inputs are 14 hand-written rows (NULLs, empty strings, tabs, 200-char strings, negatives, zero, 1e9, date edges, duplicates).
Reviewer labels were written before the authors' labels were opened (see `reviewer_labels/`). Labels: `differ` = author "wrong", `equivalent` = author "correct".

Reproduce: `python3 -I review_harness.py <spark|postgres|mysql> blind/<file>.csv out.csv`

## Raw agreement (reviewer label vs author label)

| set | agree | disagree |
|---|---|---|
| Spark (50 pairs, `BLIND_PAIRS.csv`) | 48/50 | 2 |
| Postgres (50 pairs) | 46/50 | 4 |
| MySQL (50 pairs) | 42/50 | 8 |

Reviewer labels used a judgment override on 3 Spark, 1 Postgres and 3 MySQL pairs where the harness could not run one side (the `method` column says which).

## Adjudication: who is right on each disagreement

Raw counts are not the final word. Each disagreement was checked.

**Reviewer-side errors (author label stands): 10**
- Spark P02, Postgres B46, MySQL B46: `count(distinct grp)` vs `count(*)` over `select distinct grp` differ only when grp is NULL. The sample has no NULL grp (`sample.csv`, 0 rows), so the author is right on the sample. My NULL input is outside the sample scope.
- Spark P08: `concat_ws` and `array_join` both skip NULLs in Spark and both give `''` for an all-NULL row. My DuckDB emulation returned NULL for that row. Author right.
- Postgres B03, MySQL B03: `isodow` vs `dow` differ on Sunday. The sample has Sunday d1 rows (weekday 6 present). My inputs had no Sunday. Author right. (MySQL has no `isodow`; this set's labels follow Postgres semantics.)
- Postgres B12, B17: Postgres `/` on integers truncates (1/2 = 0). My harness used DuckDB double division (1/2 = 0.5). Author right on Postgres.
- MySQL B18: `'YYYY-MM-DD'` vs `'DD-MM-YYYY'` formats differ (`strftime` shows `2026-03-02` vs `02-03-2026`). My harness dropped the format argument. Author right.
- MySQL B43: sqlglot's mysql reader rewrote `(string_to_array(tags, ','))[1]` to index `[2]`, a harness bug. Both sides return the first tag under Postgres semantics. Author right.

**Author-side error (reviewer right): 1**
- MySQL B21: `order by amount asc, id` vs `... asc nulls last, id`. In MySQL, ASC puts NULLs first. The sample has 2 NULL amounts, so the two orders differ on the sample. Author label `correct` is wrong; reviewer `differ` is right.

**Disputed, depends on MySQL semantics (not resolved): 3**
- MySQL B12, B17: MySQL `/` is decimal division (1/2 = 0.5), not integer division, and both `after` queries use `::` casts, which are not MySQL syntax. Under MySQL decimal division B17 is equivalent and B12 differs. The author's labels follow Postgres semantics. Leaning author-wrong for this set, but the set's syntax basis is itself wrong for MySQL. Needs a real MySQL server to settle.
- MySQL B06: `order by amount asc nulls first, id` vs `order by amount asc, id`. Same order in MySQL (NULLs first for ASC) if `NULLS FIRST` parses. MySQL 8 does not accept `NULLS FIRST`, so the edit may error instead. Author says wrong; the label depends on whether a syntax error counts as a changed result. Not resolved here.

## Scope and limits
- No real Postgres or MySQL server was run. The harness is DuckDB with sqlglot transpile, so it is not the reference engine.
- Harness gaps found and recorded above: integer division, format arguments, a MySQL index-base rewrite, NULL-handling for `array_join`. These are emulation issues, not data-code findings.
- Same-author caveat: all cases were written by the same author as the labels. The reviewer is one independent pass, not a second human.
- Keys: the Postgres and MySQL case-id mapping is NOT committed. `comparison.csv` carries the authors' labels by anonymised pair id, as the comparison needs.
