# Follow-up list (file only after Report 1 is acknowledged by a maintainer)

Scan 2026-12-06, pyarrow 26.0.1, 17 non-ASCII strings x ~40 string kernels vs Python str, plus DuckDB aggregates on NaN/inf (n=1 vs n=2).

## F1. pyarrow replace_substring with empty pattern (NEW, no duplicate found)
`pc.replace_substring(pa.array(["a"]), "", "-")` raises `ArrowMemoryError: realloc of size 2147483648 failed` on a 1-char input (Python returns "-a-"); with max_replacements=2 it returns "--a" (expected "-a-"). The match position does not advance on an empty match. Same class as open #55842 and #39149 (hang on empty match), so cite them. Repro: `reports/repro_arrow_replace_substring_empty.py`. Searches: `replace_substring empty`, `replace_substring_regex`: nothing matching. Title: `[C++][Compute] replace_substring with an empty pattern loops until out of memory`. Confidence high.

## F2. DuckDB regr_syy single NaN: comment on #28329 (see report 3).

## Checked, NOT bugs / already known (do not file)
- find_substring returns byte index: documented as "index in bytes".
- `\w` / `\d` ASCII-only in regex kernels: RE2 behaviour, pandas side is pandas #70770 (closed), also pandas #63683.
- upper/title/swapcase of ß, ﬁ, ŉ differ from Python (no full case mapping): known, arrow #34599; final sigma and İ lowercase also differ, same class.
- split_pattern_regex hang on empty match: already #55842.
- DuckDB other aggregates (var_samp, stddev_samp, avg, sum, covar, corr, median, mode, min/max): consistent for n=1 and n=2.
