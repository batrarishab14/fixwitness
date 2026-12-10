# Gate 1 set 2: amendment after quote check (10 Dec 2026, before any run)

Amends: FROZEN_GATE1_SET2_v2_2026-12-09.md (sha256 54c90ef3a4c4d0015714b6abe4683f877406147ca1eff4a61d3dff1838c46cb1). The frozen v2 file is NOT edited. No case has been run.

## What was checked
Every Polars, DuckDB and tzdata quote in the frozen v2 table was diffed against the raw upstream source (not a page extractor). Raw sources:
- Polars: https://raw.githubusercontent.com/pola-rs/polars/main/docs/source/releases/upgrade/2.md
- DuckDB: https://raw.githubusercontent.com/duckdb/duckdb-web/main/docs/2.0/operations_manual/migration.md
- tzdata: https://raw.githubusercontent.com/eggert/tz/main/NEWS (Release 2022f, lines 1224 to 1229)
Fetched 10 Dec 2026 from this session. Matching ignores markdown link markup and line wraps only. No words were changed.

## Result per quote

| id | raw location | result |
|---|---|---|
| E01 | polars2.md line 122 | VERIFIED, verbatim |
| E02 | polars2.md line 1631 | VERIFIED, verbatim |
| E03 | polars2.md lines 1068-1069 ("with the other operand," wraps) | VERIFIED, verbatim across a line wrap |
| E04 | polars2.md lines 519-520 ("name of their" / "leftmost argument" wraps) | VERIFIED, verbatim across a line wrap |
| E05 | polars2.md lines 1118-1119 (wraps before the code span) | VERIFIED, verbatim across a line wrap |
| U01 | duck2.md line 108 | VERIFIED, verbatim |
| U02 | duck2.md line 109 | VERIFIED, verbatim |
| U03 | duck2.md line 110 (the frozen quote drops the link markup around BLOB and BITSTRING) | VERIFIED, matches rendered text |
| U04 | duck2.md line 185 | VERIFIED, verbatim |
| T01 | tzNEWS line 1227 | VERIFIED, verbatim |
| T02 | tzNEWS line 1229 | VERIFIED, verbatim |

Totals: 11 quotes checked. 11 verified. 0 mismatched. 0 unreadable.

Note on the two Polars cases E04 and E05: the expectations are taken from the same sentences, and the examples in the raw page agree with them (E04 example output changes from 'repeat' to 'literal'; E05 example changes from decimal[2,1] to decimal[3,1]).

## Cases excluded before run
None. All 20 change cases stay in the set (pandas P01 to P09 were already checked against raw rst on 9 Dec 2026, and are unchanged).

## Pass rule, restated on the remaining count
- Remaining change cases: 20. Remaining controls: 10.
- Pass: at least 16 of 20 change cases caught (80%), AND at most 1 of 10 controls flagged (10%).
- Stop: under 12 of 20 change cases caught (below 60%).
- Scoring details unchanged from v2, including the E02 scoring note and the ORDER cases P08 and E01.

## Known gaps (unchanged)
- No NumPy change case in set 2. NumPy is covered only by control K07.

## Pre-run check status
Done for Polars, DuckDB and tzdata. Pandas quotes were checked against raw rst on 9 Dec 2026.
