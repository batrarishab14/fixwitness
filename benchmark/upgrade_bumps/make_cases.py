"""Writes the function battery used by run.py (one file per function). Written by us, before any run.

Every function is a generic pipeline operation of the kind a data pipeline performs. None is chosen
because of a known bug. The same battery runs on every version pair of its library.
"""
from pathlib import Path

HERE = Path(__file__).parent / "cases"
SCHEMA = '{"k": "str", "x": "float", "y": "int", "s": "str"}'

PANDAS = {
    "pd_groupby_sum": 'return df.groupby("k", as_index=False)["x"].sum()',
    "pd_groupby_quantile": 'return df.groupby("k")["x"].quantile(0.5)',
    "pd_groupby_cummin": 'return df.assign(c=df.groupby("k")["x"].cummin())[["k", "c"]]',
    "pd_groupby_observed_cat": 'return df.assign(k=df.k.astype("category")).groupby("k", observed=False)["x"].min()',
    "pd_value_counts": 'return df["k"].value_counts(dropna=False).reset_index()',
    "pd_int_division": 'return df.assign(q=df.y / 2, r=df.y // 3)[["q", "r"]]',
    "pd_sort_nulls": 'return df.sort_values("x", na_position="first")',
    "pd_merge_self": 'return df[["k", "x"]].merge(df.groupby("k", as_index=False)["x"].mean(), on="k", suffixes=("", "_m"))',
    "pd_str_split": 'return df.assign(p=df.s.str.split("-").str[0])[["p"]]',
    "pd_rolling_mean": 'return df.sort_values("y")["x"].rolling(2, min_periods=1).mean()',
    "pd_round_int": 'return df.assign(r=df.x.round(0).astype("Int64"))[["r"]]',
    "pd_groupby_nunique": 'return df.groupby("k")["s"].nunique()',
}
POLARS = {
    "pl_group_sum": 'return df.group_by("k").agg(pl.col("x").sum()).sort("k")',
    "pl_group_median": 'return df.group_by("k").agg(pl.col("x").median()).sort("k")',
    "pl_int_division": 'return df.select(pl.col("y") / 2, pl.col("y") // 3)',
    "pl_sort_nulls": 'return df.sort("x", nulls_last=False)',
    "pl_str_split": 'return df.select(pl.col("s").str.split("-").list.first().alias("p"))',
    "pl_rolling_mean": 'return df.sort("y").select(pl.col("x").rolling_mean(2, min_samples=1))',
    "pl_unique_first": 'return df.unique(subset=["k"], keep="first", maintain_order=True)',
    "pl_round_int": 'return df.select(pl.col("x").round(0).cast(pl.Int64).alias("r"))',
    "pl_self_join": 'return df.join(df.group_by("k").agg(pl.col("x").mean().alias("m")), on="k")',
    "pl_n_unique": 'return df.group_by("k").agg(pl.col("s").n_unique()).sort("k")',
    "pl_is_in": 'return df.select(pl.col("k").is_in(["a", "b"]).alias("hit"))',
}
DUCKDB = {  # run through duckdb on a pandas frame; the pandas version is held fixed, only duckdb moves
    "db_int_division": 'return duckdb.sql("select y / 2 as a, y % 2 as b, -y / 2 as c from df").df()',
    "db_order_nulls": 'return duckdb.sql("select x from df order by x").df()',
    "db_group_sum": 'return duckdb.sql("select k, sum(x) as s from df group by k order by k").df()',
    "db_median": 'return duckdb.sql("select k, median(x) as m from df group by k order by k").df()',
    "db_string_split": 'return duckdb.sql("select split_part(s, \'-\', 1) as p from df order by p").df()',
    "db_round": 'return duckdb.sql("select round(x) as r from df order by r").df()',
    "db_count_distinct": 'return duckdb.sql("select k, count(distinct s) as n from df group by k order by k").df()',
    "db_null_concat": 'return duckdb.sql("select k || s as c from df order by c").df()',
    "db_approx_quantile": 'return duckdb.sql("select approx_quantile(x, 0.5) as q from df").df()',
}
HEAD = {"pandas": "import pandas as pd\n", "polars": "import polars as pl\n", "duckdb": "import duckdb\n"}
for stack, table in (("pandas", PANDAS), ("polars", POLARS), ("duckdb", DUCKDB)):
    for name, body in table.items():
        src = f'"""Battery function {name} ({stack}). Written before any run; not tuned."""\n'
        src += HEAD[stack] + (("import polars as pl\n" if stack == "polars" else ""))
        if stack == "duckdb":  # explicit register: DuckDB 0.10.x mis-resolves the name `df` in replacement scans
            body = body.replace('duckdb.sql("', 'con.sql("').replace('").df()', '").df()')
            body = "con = duckdb.connect(); con.register(\"df\", df); " + body
        src += f"\nSCHEMA = {SCHEMA}\n\n\ndef f(df):\n    {body}\n"
        (HERE / f"{name}.py").write_text(src, encoding="utf-8")
print(len(PANDAS) + len(POLARS) + len(DUCKDB), "cases written")
