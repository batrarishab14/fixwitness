"""Gate 1 set 2 case code (FROZEN expectations live in
upgrade/gate1_set2/FROZEN_GATE1_SET2_v2_2026-12-09.md and the amendment of 10 Dec 2026).

This module only DEFINES the cases. Nothing here runs a case when imported.
Expectations, pins and scoring are copied from the frozen file and must not change.

Each case is a dict:
  id, lib, old, new       : pinned versions (old -> new)
  expected                : "FAIL" (a change is expected), "ORDER" (order-only change), "NONE" (control)
  schema                  : input schema, described per argument
  fn                      : callable(inputs) -> value that the runner compares old vs new
  notes                   : flags for the runner (cow_view / numpy / order)
"""

from datetime import datetime, timezone
from decimal import Decimal
from importlib.resources import files
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import polars as pl
import duckdb


# ---------------------------------------------------------------- pandas (2.2.3 -> 3.0.0)

def p01_to_json_decimal(inp):
    df = pd.DataFrame({"amt": [Decimal("1.5"), Decimal("2.25")]})
    return df.to_json(orient="records")


def p02_fillna_inplace_return(inp):
    s = pd.Series([1.0, np.nan, 3.0])
    r = s.fillna(0, inplace=True)
    return ("none" if r is None else "object", None if r is None else r.tolist())


def p03_union_empty_object_index(inp):
    a = pd.Index([], dtype=object)
    b = pd.Index([1, 2, 3], dtype="int64")
    r = a.union(b)
    return str(r.dtype)


def p04_index_copies_ndarray(inp):
    # CoW/view pattern: does the Index alias the caller's ndarray?
    arr = np.array([1, 2, 3], dtype="int64")
    idx = pd.Index(arr)
    arr[0] = -999
    return idx.tolist()


def p05_index_eq_series_type(inp):
    idx = pd.Index([1, 2, 3])
    ser = pd.Series([1, 2, 3])
    return [type(idx == ser).__name__, type(ser == idx).__name__]


def p06_isinf_on_index(inp):
    idx = pd.Index([1.0, np.inf])
    return type(np.isinf(idx)).__name__


def p07_categoricalindex_append(inp):
    a = pd.CategoricalIndex(["x", "y"])
    b = pd.Index([1, 2], dtype="int64")
    return str(a.append(b).dtype)


def p08_groups_sort_false_order(inp):
    # ORDER case: compare the key order only
    df = pd.DataFrame({"k": ["b", "a", "c", "a"], "v": [1, 2, 3, 4]})
    return list(df.groupby("k", sort=False).groups.keys())


def p09_groupby_level_list_keys(inp):
    df = pd.DataFrame({"v": [1, 2, 3]}, index=pd.Index(["a", "b", "a"], name="k"))
    return [type(key).__name__ for key, _ in df.groupby(level=["k"])]


# ---------------------------------------------------------------- polars (1.33.1 -> 2.0.0)

def e01_read_csv_columns_order(inp):
    # ORDER case: compare the column order only. inp["path"] is a CSV with header a,b,c.
    return pl.read_csv(inp["path"], columns=["c", "a", "b"]).columns


def e02_is_in_decimal_needle(inp):
    data = pl.Series("x", [1.5, 2.0])
    needle = pl.Series("n", [Decimal("1.5")], dtype=pl.Decimal(2, 1))
    return data.is_in(needle).to_list()


def e03_struct_arithmetic_field_dtypes(inp):
    s = pl.Series("s", [{"a": 1, "b": 2.0}])
    out = (s + 1).struct.unnest()
    return {name: str(dt) for name, dt in out.schema.items()}


def e04_repeat_output_name(inp):
    return pl.repeat(3, n=3, dtype=pl.Int8, eager=True).name


def e05_decimal_round_precision(inp):
    s = pl.Series("s", [Decimal("9.5")], dtype=pl.Decimal(2, 1))
    return str(s.round(0).dtype)


# ---------------------------------------------------------------- tzdata (2022.5 -> 2022.6)
# Zone files are read from the installed tzdata package, not the system zoneinfo.

def _tz_from_package(name):
    return ZoneInfo.from_file(files("tzdata.zoneinfo").joinpath(name).open("rb"))


def t01_mexico_city_june_2023(inp):
    z = _tz_from_package("America/Mexico_City")
    return str(datetime(2023, 6, 1, 12, tzinfo=z).utcoffset())


def t02_fiji_december_2022(inp):
    z = _tz_from_package("Pacific/Fiji")
    dt = datetime(2022, 12, 15, 12, tzinfo=timezone.utc).astimezone(z)
    return str(dt.utcoffset())


# ---------------------------------------------------------------- duckdb (1.2.2 -> 2.0.0)

def u01_regex_operator(inp):
    return duckdb.sql("SELECT 'abc' ~ 'b'").fetchall()


def u02_factorial_precedence(inp):
    return duckdb.sql("SELECT 2 * 3!").fetchall()


def u03_hex_literal_type(inp):
    rel = duckdb.sql("SELECT X'41' AS v")
    return {"types": [str(t) for t in rel.types], "rows": rel.fetchall()}


def u04_untyped_null_column(inp):
    con = duckdb.connect()
    con.sql("CREATE TABLE t AS SELECT NULL AS x")
    return con.sql("DESCRIBE t").fetchall()


# ---------------------------------------------------------------- controls (expect no difference)

def k07_numpy_float_add(inp):
    return (np.array([1.0, 2.5]) + np.array([0.5, 0.25])).tolist()


def k11_pandas_sort_values_int(inp):
    return pd.DataFrame({"x": [3, 1, 2]}).sort_values("x").to_dict("list")


def k12_pandas_groupby_mean_float(inp):
    df = pd.DataFrame({"k": ["a", "b", "a"], "v": [1.0, 2.0, 3.0]})
    return df.groupby("k")["v"].mean().to_dict()


def k14_polars_filter_select(inp):
    df = pl.DataFrame({"x": [1, 2, 3], "y": [4, 5, 6], "z": [7, 8, 9]})
    return df.filter(pl.col("x") > 1).select("x", "y").to_dict(as_series=False)


def k15_polars_inner_join_int(inp):
    a = pl.DataFrame({"k": [1, 2, 3], "va": [10, 20, 30]})
    b = pl.DataFrame({"k": [2, 3, 4], "vb": [200, 300, 400]})
    return a.join(b, on="k", how="inner").sort("k").to_dict(as_series=False)


def k16_polars_group_by_sum_float(inp):
    df = pl.DataFrame({"k": ["a", "b", "a"], "v": [1.0, 2.0, 3.0]})
    return df.group_by("k").agg(pl.col("v").sum()).sort("k").to_dict(as_series=False)


def k17_duckdb_order_by_int(inp):
    con = duckdb.connect()
    con.sql("CREATE TABLE t AS SELECT * FROM (VALUES (3), (1), (2)) v(x)")
    return con.sql("SELECT x FROM t ORDER BY x").fetchall()


def k18_duckdb_count_sum_where(inp):
    con = duckdb.connect()
    con.sql("CREATE TABLE t AS SELECT * FROM (VALUES (1), (2), (3)) v(x)")
    return con.sql("SELECT COUNT(*), SUM(x) FROM t WHERE x > 1").fetchall()


def k19_duckdb_group_by_int(inp):
    con = duckdb.connect()
    con.sql("CREATE TABLE t AS SELECT * FROM (VALUES (1, 5), (1, 6), (2, 7)) v(k, x)")
    return con.sql("SELECT k, COUNT(*) FROM t GROUP BY k ORDER BY k").fetchall()


def k20_pandas_pivot_table_sum(inp):
    df = pd.DataFrame({"k": ["a", "a", "b"], "c": ["x", "y", "x"], "v": [1, 2, 3]})
    return df.pivot_table(index="k", columns="c", values="v", aggfunc="sum").to_dict()


# ---------------------------------------------------------------- registry

CASES = [
    # id,  lib,      old,     new,     expected, fn,                              notes
    dict(id="P01", lib="pandas", old="2.2.3", new="3.0.0", expected="FAIL", fn=p01_to_json_decimal, notes=""),
    dict(id="P02", lib="pandas", old="2.2.3", new="3.0.0", expected="FAIL", fn=p02_fillna_inplace_return, notes=""),
    dict(id="P03", lib="pandas", old="2.2.3", new="3.0.0", expected="FAIL", fn=p03_union_empty_object_index, notes=""),
    dict(id="P04", lib="pandas", old="2.2.3", new="3.0.0", expected="FAIL", fn=p04_index_copies_ndarray, notes="cow_view"),
    dict(id="P05", lib="pandas", old="2.2.3", new="3.0.0", expected="FAIL", fn=p05_index_eq_series_type, notes=""),
    dict(id="P06", lib="pandas", old="2.2.3", new="3.0.0", expected="FAIL", fn=p06_isinf_on_index, notes=""),
    dict(id="P07", lib="pandas", old="2.2.3", new="3.0.0", expected="FAIL", fn=p07_categoricalindex_append, notes=""),
    dict(id="P08", lib="pandas", old="2.2.3", new="3.0.0", expected="ORDER", fn=p08_groups_sort_false_order, notes="order"),
    dict(id="P09", lib="pandas", old="2.2.3", new="3.0.0", expected="FAIL", fn=p09_groupby_level_list_keys, notes=""),
    dict(id="E01", lib="polars", old="1.33.1", new="2.0.0", expected="ORDER", fn=e01_read_csv_columns_order, notes="order; needs inp path"),
    dict(id="E02", lib="polars", old="1.33.1", new="2.0.0", expected="FAIL", fn=e02_is_in_decimal_needle, notes="new side raises: see frozen scoring note"),
    dict(id="E03", lib="polars", old="1.33.1", new="2.0.0", expected="FAIL", fn=e03_struct_arithmetic_field_dtypes, notes=""),
    dict(id="E04", lib="polars", old="1.33.1", new="2.0.0", expected="FAIL", fn=e04_repeat_output_name, notes=""),
    dict(id="E05", lib="polars", old="1.33.1", new="2.0.0", expected="FAIL", fn=e05_decimal_round_precision, notes=""),
    dict(id="T01", lib="tzdata", old="2022.5", new="2022.6", expected="FAIL", fn=t01_mexico_city_june_2023, notes=""),
    dict(id="T02", lib="tzdata", old="2022.5", new="2022.6", expected="FAIL", fn=t02_fiji_december_2022, notes=""),
    dict(id="U01", lib="duckdb", old="1.2.2", new="2.0.0", expected="FAIL", fn=u01_regex_operator, notes=""),
    dict(id="U02", lib="duckdb", old="1.2.2", new="2.0.0", expected="FAIL", fn=u02_factorial_precedence, notes=""),
    dict(id="U03", lib="duckdb", old="1.2.2", new="2.0.0", expected="FAIL", fn=u03_hex_literal_type, notes=""),
    dict(id="U04", lib="duckdb", old="1.2.2", new="2.0.0", expected="FAIL", fn=u04_untyped_null_column, notes=""),
    dict(id="K07", lib="numpy", old="1.26.3", new="1.26.4", expected="NONE", fn=k07_numpy_float_add, notes="numpy"),
    dict(id="K11", lib="pandas", old="2.2.0", new="2.2.1", expected="NONE", fn=k11_pandas_sort_values_int, notes=""),
    dict(id="K12", lib="pandas", old="2.1.3", new="2.1.4", expected="NONE", fn=k12_pandas_groupby_mean_float, notes=""),
    dict(id="K14", lib="polars", old="1.32.0", new="1.32.1", expected="NONE", fn=k14_polars_filter_select, notes=""),
    dict(id="K15", lib="polars", old="1.32.1", new="1.32.2", expected="NONE", fn=k15_polars_inner_join_int, notes=""),
    dict(id="K16", lib="polars", old="1.33.0", new="1.33.1", expected="NONE", fn=k16_polars_group_by_sum_float, notes=""),
    dict(id="K17", lib="duckdb", old="1.1.0", new="1.1.1", expected="NONE", fn=k17_duckdb_order_by_int, notes=""),
    dict(id="K18", lib="duckdb", old="1.1.1", new="1.1.2", expected="NONE", fn=k18_duckdb_count_sum_where, notes=""),
    dict(id="K19", lib="duckdb", old="1.2.0", new="1.2.1", expected="NONE", fn=k19_duckdb_group_by_int, notes=""),
    dict(id="K20", lib="pandas", old="2.2.1", new="2.2.2", expected="NONE", fn=k20_pandas_pivot_table_sum, notes=""),
]

assert len(CASES) == 30, len(CASES)
assert len({c["id"] for c in CASES}) == 30
