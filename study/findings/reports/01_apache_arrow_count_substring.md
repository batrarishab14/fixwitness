# REPORT 1 (file first): apache/arrow, count_substring / count_substring_regex

Confidence: high. Re-run 2026-12-06 on latest PyPI release **pyarrow 26.0.1** (also 22.0.0, 18.1.0), pandas 3.1.2, Python 3.13: still reproduces.
Duplicate search (GitHub issue search API, 2026-12-06): `count_substring`, `count_substring_regex`, `utf8 count empty match` in apache/arrow: no issue on this. Closest unrelated: #29497. Related open empty-match bugs (different functions, cite for context): #55842 (split_pattern_regex hangs on empty match), #39149 (replace_substring_regex hangs, negative max_replacements). Could not check: GitHub issue pages' full text (fetch rate limited), JIRA-era archived issues, mailing list.

## Where to file
https://github.com/apache/arrow/issues/new/choose -> pick "Bug Report" (or "Bug report / issue" form). Fields:
- **Title:** `[C++][Compute] count_substring / count_substring_regex miscount empty and anchor matches on non-ASCII strings`
- **Describe the bug, including details regarding any error messages, version, and platform:** paste the text below.
- **Component(s):** select `C++` and `Python` if offered.

## Text to paste
```
`pyarrow.compute.count_substring("")` and `count_substring_regex` with zero-width patterns give wrong counts. Empty matches are counted per byte instead of per code point, and zero-width anchors are counted more than once.

Repro (pure pyarrow):

    import pyarrow as pa, pyarrow.compute as pc
    a = pa.array(["a", "ß", "😀"])
    print(pc.count_substring(a, "").to_pylist())          # [2, 3, 5]
    print(pc.count_substring_regex(a, "^").to_pylist())   # [2, 3, 5]
    print(pc.count_substring_regex(a, "$").to_pylist())   # [2, 2, 2]

Expected (matches Python `len(re.findall(pat, s))`):

    count_substring(a, "")        -> [2, 2, 2]   (len(s)+1)
    count_substring_regex(a, "^") -> [1, 1, 1]
    count_substring_regex(a, "$") -> [1, 1, 1]

Actual: "ß" (2 bytes) gives 3 and "😀" (4 bytes) gives 5, so the result depends on UTF-8 byte length. "^" on "a" gives 2 and "$" gives 2.

User-visible effect: pandas 3 (pyarrow-backed default str dtype) `pd.Series(["a","ß","😀"]).str.count("")` returns [2, 3, 5], while dtype=object returns [2, 2, 2]. Same for patterns like "a*".

Versions: pyarrow 26.0.1 (also reproduced on 22.0.0 and 18.1.0), Python 3.13, Linux x86_64, pip wheels.

Disclosure: I found this with AI-assisted differential testing (Python `re` as oracle) and reproduced it myself before reporting.
```
(Edit the last line if it is not true for you; only say "reproduced it myself" after running the repro yourself. Arrow's contributing guide asks for disclosure of AI assistance; check https://arrow.apache.org/docs/developers/overview.html before posting in case the wording changed. I could not verify the current policy text.)

Run first: `pip install -U pyarrow && python study/findings/reports/repro_arrow_count_empty_match.py`
