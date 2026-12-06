# Finding 01: `pyarrow.compute.count_substring*` miscounts empty/anchor matches; breaks pandas 3 `str.count`

Status: ready to file by the owner (nothing has been filed or sent). Confidence: **high** (reproduced on 3 pyarrow versions, minimal pure-pyarrow repro).
Date found: 2026-12-06. Found by: differential scan of pandas `str` accessor (arrow-backed vs object dtype) against Python `re` as oracle.

## Versions
pyarrow 26.0.1, 22.0.0, 18.1.0 (all same); pandas 3.1.2; Python 3.13.

## Minimal repro (no pandas)
`python study/findings/repro_arrow_count_empty_match.py`

```python
import pyarrow as pa, pyarrow.compute as pc
a = pa.array(["a", "ß", "😀"])
pc.count_substring(a, "")        # [2, 3, 5]   expected [2, 2, 2]  (len+1, like Python)
pc.count_substring_regex(a, "^") # [2, 3, 5]   expected [1, 1, 1]
pc.count_substring_regex(a, "$") # [2, 2, 2]   expected [1, 1, 1]
```

## What is wrong
1. Empty-match counting walks **bytes**, not code points: `'ß'` (2 bytes) gives 3, `'😀'` (4 bytes) gives 5. Expected 2 each (match before and after the one character).
2. Zero-width anchors are counted more than once: `^` on `"a"` gives 2 and `$` gives 2. A non-global anchor can match once per string.

## User-visible impact (pandas >= 3, default string dtype is pyarrow-backed)
```
pd.Series(["a","ß","😀"]).str.count("")  -> [2, 3, 5]
pd.Series(["a","ß","😀"], dtype=object).str.count("") -> [2, 2, 2]
```
Same code returns different numbers depending on dtype and on whether the text is ASCII. Also affects `str.count("^")`, `str.count("$")`, `str.count("a*")`. Real-world patterns that can match empty (`x*`, `\s*`) hit this.

## Duplicate search (2026-12-06, GitHub search API, issues + PRs)
- apache/arrow: queries `count_substring`, `count_substring_regex`, `count_substring empty`, `count_substring_regex anchor`: no issue about this. Closest: #29497 (binary types in regex functions), unrelated.
- pandas-dev/pandas: `str.count empty pattern`, `str.count pyarrow non-ascii`, `str.count anchor`: nothing. Closest: #70770 (`\w` `\d` ASCII-only with default str dtype; different bug).
- Related known pyarrow-vs-Python text issues, already reported (so NOT new): arrow #34599 (`utf8_upper` on ẞ/ß), #46589 (`utf8_is_digit` vs `isdigit`), pandas #52037, #63105.
Search is keyword based, so a maintainer may still know of a duplicate. Re-check before filing.

## Suggested report target
apache/arrow (C++ compute kernel, component `[C++][Compute]`), with a pandas cross-reference. Workaround for pandas users: `dtype=object` or `pd.StringDtype("python")` for `str.count` with empty-matching patterns.

## Disclosure note
Found with AI assistance and a differential test; the owner should reproduce locally with the repro script before filing.
