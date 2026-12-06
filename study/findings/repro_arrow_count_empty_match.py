"""Repro: pyarrow count_substring / count_substring_regex miscounts empty matches on non-ASCII text.
Run: python repro_arrow_count_empty_match.py   (needs pyarrow, pandas>=3 optional)"""
import re
import pyarrow as pa
import pyarrow.compute as pc

s = ["a", "ß", "😀"]
arr = pa.array(s)
print("pyarrow", pa.__version__)
print("python len+1 (empty pattern)  :", [len(x) + 1 for x in s])
print("count_substring(x, '')        :", pc.count_substring(arr, "").to_pylist())
print("python findall('^')           :", [len(re.findall("^", x)) for x in s])
print("count_substring_regex(x, '^') :", pc.count_substring_regex(arr, "^").to_pylist())
print("python findall('$')           :", [len(re.findall("$", x)) for x in s])
print("count_substring_regex(x, '$') :", pc.count_substring_regex(arr, "$").to_pylist())

try:
    import pandas as pd
    print("pandas", pd.__version__)
    for pat in ["", "^", "$", "a*"]:
        a = pd.Series(s, dtype="string[pyarrow]").str.count(pat).tolist()
        o = pd.Series(s, dtype=object).str.count(pat).tolist()
        print(f"str.count({pat!r}): arrow-backed={a} object={o}")
except ImportError:
    pass
