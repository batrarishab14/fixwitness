# Selection rule for the silent-change record (written 9 Dec 2026, before any run)

Who chose: the rule below, fixed in advance. No version was picked because it had a known difference.

Rule R1, same for every library:
1. Take the PyPI release list as of 9 Dec 2026 (`pip index versions <lib>`), final releases only (no pre-releases).
2. Group releases into minor series (X.Y). For each series take its latest patch.
3. Take the newest 5 minor series. Pair each series with the next newer one: 4 adjacent pairs ("bumps").
4. Each bump is one row set: the battery of functions in `benchmark/upgrade_bumps/cases` run under the older and the newer pin.
5. Python 3.12 for both sides. No numpy pin (the resolver chooses).

Exceptions (stated, not hidden): none for pandas, Polars or DuckDB. sqlglot and PySpark are not in this run; see RESULTS.md.

Resulting bumps (4 per library):
- pandas:  2.1.4 -> 2.2.3, 2.2.3 -> 2.3.3, 2.3.3 -> 3.0.6, 3.0.6 -> 3.1.2
- DuckDB:  1.2.2 -> 1.3.2, 1.3.2 -> 1.4.5, 1.4.5 -> 1.5.6, 1.5.6 -> 2.0.1 (pandas 2.2.3 pinned for the pandas-based cases)
- Polars:  1.43.2 -> 1.44.2, 1.44.2 -> 2.0.0, 2.0.0 -> 2.1.0, 2.1.0 -> 2.2.0

Battery: the 32 functions in benchmark/upgrade_bumps/cases, written by us before this run (same-author caveat).
Labels: this run is UNTUNED (one run, no harness change after seeing results). Any harness fix found after seeing results must be labelled tuned.
