# Fresh set 2, first and only run (11 Dec, py3.13, duckdb 1.5.6, sqlglot 30.8.0, pandas 3.1.2), UNTUNED
Set authored and probe-labelled before the round-2 fixes, hash committed in 0566c31 before this run. 20 cases by Claude (same author as the tool); H10 was dropped by the probe (not divergent), so 11 mutations + 8 controls were run. The fixes were designed from the failures of fresh set 1, not of this set.
- Mutations: caught 8/11 (73%): H02, H03, H04, H05, H06, H08, H11, H12. Wrong PASS 3: H01 (cutoff one year shorter: generated dates never fall in that window), H07 (missing-column default: the column is always present), H09 (reversed subtraction: the derived second frame repeats the first frame's values, so both signs give 0).
- Controls: PASS 8/8, FAIL 0.
- Kill rule: 73% < 80%, so the narrowed .py claim stays; no further rounds.
