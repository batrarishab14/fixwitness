"""Battery function ps_wide_01 (PySpark SQL, 24 expressions). Written before any run; untuned.

Each expression is one column of a Spark SQL select over the input rows. Errors become ERROR <type> per row.
"""
import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}
EXPRS = [
    "round(x, 1)", "round(x, 0)", "floor(x)", "ceil(x)", "x % 3", "y / 2", "y div 2", "y / 0", "cast(x as int)",
    "upper(s)", "substring(s, 2, 3)", "length(s)", "concat_ws('-', s, k)", "split(s, ',')[0]", "coalesce(s, 'z')",
    "sum(x) over (partition by k)", "avg(y) over (partition by k order by y)", "row_number() over (partition by k order by y)",
    "rank() over (order by x)", "lag(x, 1) over (order by y)", "percentile_approx(x, 0.5) over (partition by k)",
    "sign(y)", "sqrt(abs(x))", "cast(y as string)",
]


def f(df):
    from pyspark.sql import SparkSession
    spark = SparkSession.builder.master("local[1]").config("spark.ui.enabled", "false").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    sdf = spark.createDataFrame(df.assign(_id=range(len(df))))
    sdf.createOrReplaceTempView("t")
    out = {}
    for i, e in enumerate(EXPRS):
        try:
            rows = spark.sql(f"select ({e}) as v, _id from t order by _id").collect()
            vals = ["NULL" if r["v"] is None else str(r["v"]) for r in rows]
        except Exception as exc:
            vals = ["ERROR " + type(exc).__name__] * len(df)
        out["c%03d" % i] = vals
    return pd.DataFrame(out, index=range(len(df)))
