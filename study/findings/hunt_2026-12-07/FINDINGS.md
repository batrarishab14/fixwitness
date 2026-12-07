# Cross-engine hunt, 7 Dec 2026

Method: ran the same operation across DuckDB 2.0.1, SQLite, pandas 3.0.5, Polars 2.2.0 and pyarrow 26.0.1, plus a Python oracle, on edge inputs. Then fuzzed ~870 edge-argument calls of pyarrow and Polars kernels in subprocesses (crash, hang, OOM detection). Disagreements were triaged into documented behaviour, existing issues, and new candidates. Duplicate check was a GitHub issue keyword search on each upstream repo (a miss on keywords is not proof of novelty). Nothing has been filed. Harness scripts are in `harness/`; every candidate reproduces with `python repro_all.py` (output in `repro_all.out`).

## Counts (from commands)

- Operations compared in the string and numeric passes: 28 + 43, with 72+ disagreeing engine pairs in the numeric pass; almost all are documented semantics (rounding mode, NaN ordering, sign of modulo, Unicode case rules, int overflow wrap).
- Edge-argument fuzz cases run: 596 (pyarrow) + 274 (Polars/DuckDB).
- Property checks that found nothing: float repr round-trip for 20,000 doubles through string, JSON and CSV in DuckDB, Polars, pyarrow and pandas (only pandas `read_csv` default parser is not exact, a documented option); 5,000 timestamps for ISO week/year, weekday, day of year, truncation and strftime across 5 libraries (0 mismatches).
- Candidates: 8 new plus 2 already logged (FINDING_01, FINDING_02). Duplicates of existing upstream issues: 5 (listed below). Confirmed reproducible on current releases: all 8 new.

## Ranked new candidates (H01-H08)

| # | Library | What | Severity | Why it is a bug and not a documented difference |
|---|---|---|---|---|
| H01 | pyarrow `replace_substring` | Empty pattern allocates until it fails (ArrowMemoryError at 1 GB step, unbounded without a limit). | high (DoS/OOM) | Python, Polars and pyarrow's own `replace_substring_regex` all return `-a-b-c-`. |
| H04 | pyarrow `unique`, `group_by`, `value_counts`, `is_in` | -0.0 and 0.0 are distinct groups. `is_in` is asymmetric: `[0.0,-0.0] in {0.0}` gives `[True, False]` while `equal` says they are equal. | high for correctness (silent wrong group counts) | Polars, pandas, DuckDB all merge them. IEEE equality and pyarrow's own `equal` say equal. |
| H07 | pandas and Polars `rolling` sum/mean | Once a window sum overflows to inf, every later window is NaN even when the true windowed sum is finite. | medium | DuckDB frame sum and a plain two-term sum give finite results. Likely known for inf inputs in pandas, but this is the overflow variant. |
| H03 | pyarrow `round` | `ndigits <= -309` returns the input unchanged; `-308` gives 0.0. | low | Python and DuckDB return 0.0. |
| H02 | pyarrow `utf8_lpad/rpad/center` | Negative width raises internal "Negative buffer resize" error (and on one longer input set returned NUL characters in an earlier run). | low | Related to open #51222 (binary_slice) but a different kernel. Polars gives a clear error, Python returns the string. |
| H05 | pandas `Series.round`, numpy `np.round` | `round(1e308, 2)` returns inf (multiply overflows). | low | Python, Polars, DuckDB return 1e308. |
| H06 | DuckDB `sign` | `sign(NaN)` returns 0. | low | Polars, pyarrow, numpy return NaN. Arguably unspecified, so weakest candidate. |
| H08 | Polars `str.to_date`/`to_datetime` with `%y` | 69 maps to 2069. | low | POSIX, Python, pandas, DuckDB map 69 to 1969. Chrono pivot; may be considered intended. |

## Already reported upstream (do not file)

- pyarrow `split_pattern_regex` with an empty-matching pattern hangs or OOMs: apache/arrow #55842.
- pyarrow `utf8_slice_codeunits` extreme start/step wrong results and "Negative buffer resize": #55509, #51222.
- pyarrow `strptime` rolls Feb 30 to Mar 1: #31374.
- pandas 3 default `str` dtype regex `\w`, `\s`, `\b` ASCII-only vs Python: #70770 (closed), #63683 (open); `ß` upper: #52037.
- pyarrow `count_substring('')` counts bytes: our FINDING_01.

## Documented or intended, not counted

DuckDB `round` half-away vs half-even elsewhere; modulo sign conventions; DuckDB NaN equals NaN and sorts last; integer overflow wrap in Polars/pyarrow unchecked kernels; DuckDB `trim` only strips spaces; `lpad` truncation; pyarrow `microsecond` returns the sub-millisecond part; `years_between` counts calendar boundaries; pyarrow cast accepts `0x10` as an int (also DuckDB); Unicode special-casing differences.

## Honest read

The common-path semantics of these five libraries agree far more than expected: 20,000 float round-trips and 5,000 timestamps found nothing. Real bugs were in unusual-argument corners of pyarrow kernels (empty patterns, negative sizes, signed zero). So the yield of this method is a handful of low-to-medium severity bugs, not ten high-impact ones. Version-diff mode (old vs new pins) was not run in this pass.

## Next steps (not done)

1. Re-run H01-H08 against the nightly builds before filing.
2. Owner decides on filing (hold stays). H01 and H04 are the ones worth filing first.
3. Extend the fuzz to DuckDB functions and to pandas `str` accessor with object vs `str` dtype, and to version-diff across the last 3 releases of each library.
