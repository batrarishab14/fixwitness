# Gate 1 set 2: case code

`cases.py` defines the 30 frozen IDs (20 change, 10 control). Expectations, pins and the scoring rule are copied from
`../FROZEN_GATE1_SET2_v2_2026-12-09.md` and `../FROZEN_GATE1_SET2_AMENDMENT_QUOTE_CHECK_2026-12-10.md`. Nothing here changes them.

No case has been run. Importing the module runs nothing; it only defines functions and the `CASES` registry.

## Input schemas
Inputs are fixed literals inside each function, so there is no generator. The schema is the literal's columns and dtypes:

| id | input |
|---|---|
| P01 | DataFrame `amt`: Decimal ("1.5", "2.25") |
| P02 | Series float64 [1.0, NaN, 3.0] |
| P03 | Index object [] (empty) and Index int64 [1,2,3] |
| P04 | ndarray int64 [1,2,3], mutated after the Index is built |
| P05 | Index int64 [1,2,3] and Series int64 [1,2,3] |
| P06 | Index float64 [1.0, inf] |
| P07 | CategoricalIndex ["x","y"] and Index int64 [1,2] |
| P08 | DataFrame k object ["b","a","c","a"], v int64 (ORDER case) |
| P09 | DataFrame v int64, index named k object ["a","b","a"] |
| E01 | CSV file with header a,b,c (runner writes it; ORDER case) |
| E02 | Series float64 [1.5, 2.0]; needle Decimal(2,1) [1.5] |
| E03 | Struct {a: int64, b: float64} with one row |
| E04 | `pl.repeat(3, n=3, dtype=Int8)` (no input) |
| E05 | Decimal(2,1) [9.5] |
| T01 | tzdata package zone file America/Mexico_City, 2023-06-01 12:00 |
| T02 | tzdata package zone file Pacific/Fiji, 2022-12-15 12:00 UTC |
| U01 | none (SQL literal) |
| U02 | none (SQL literal) |
| U03 | none (SQL literal) |
| U04 | none (CREATE TABLE literal) |
| K07 | float64 [1.0, 2.5] + [0.5, 0.25] (numpy) |
| K11 | int64 [3,1,2] |
| K12 | DataFrame k ["a","b","a"], v float64 [1,2,3] |
| K14 | DataFrame x,y,z int64, 3 rows |
| K15 | two int64 frames joined on k |
| K16 | DataFrame k str, v float64 |
| K17 | int64 [3,1,2] |
| K18 | int64 [1,2,3] |
| K19 | (k,x) int64 rows |
| K20 | DataFrame k,c str, v int64 |

## Flags for the runner
- `notes="cow_view"`: P04 depends on whether the Index aliases the caller's ndarray (view semantics).
- `notes="numpy"`: K07 is the only NumPy case in set 2. Set 2 has no NumPy change case.
- `notes="order"`: P08 and E01 are order-only cases. Compare order only, as the frozen file says.
- E02 new-side raise: scored under the frozen scoring note (ERROR counts as not caught).

## Known caveats (not changes to expectations)
- P04 expects a copy on 3.0 and aliasing on 2.2.3. The harness must not let copy-on-write mask that.
- T01 and T02 read the zone files from the installed `tzdata` package, not the system zoneinfo.
