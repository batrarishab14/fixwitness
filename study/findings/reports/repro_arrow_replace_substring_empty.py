"""pyarrow replace_substring with an empty pattern never terminates its match loop: it raises ArrowMemoryError
(tiny input, ~2 GiB realloc) instead of returning like Python str.replace. Run in a memory-limited shell."""
import pyarrow as pa, pyarrow.compute as pc
print("pyarrow", pa.__version__)
a = pa.array(["a"])
print("python 'a'.replace('', '-')          :", "a".replace("", "-"))                         # -a-
print("max_replacements=2                   :", pc.replace_substring(a, "", "-", max_replacements=2).to_pylist(), " python:", ["a".replace("", "-", 2)])
try:
    print(pc.replace_substring(a, "", "-").to_pylist())
except pa.ArrowMemoryError as e:
    print("ArrowMemoryError:", e)
