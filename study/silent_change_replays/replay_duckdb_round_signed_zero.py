"""Replay: DuckDB round() of a small negative number that rounds to zero. Does the sign of the zero result change?
Inputs: -0.0, -0.3, -0.4, -0.5, -0.49999 (DOUBLE, registered from a pandas frame as the battery does).
A sign change means the printed signbit differs between versions; the numeric value (0) does not.
    uv run -q --no-project --python 3.12 --with duckdb==1.3.2 --with pandas==2.2.3 --with numpy python replay_duckdb_round_signed_zero.py
    uv run -q --no-project --python 3.12 --with duckdb==1.4.5 --with pandas==2.2.3 --with numpy python replay_duckdb_round_signed_zero.py
"""
import math
import duckdb
import pandas as pd

vals = [-0.0, -0.3, -0.4, -0.5, -0.49999]
df = pd.DataFrame({"x": vals})
con = duckdb.connect()
con.register("df", df)
rows = con.execute("select x, round(x) as r from df order by x").fetchall()
print(duckdb.__version__, " ".join(f"{x}->{r!r}(neg={math.copysign(1, r) < 0})" for x, r in rows))
