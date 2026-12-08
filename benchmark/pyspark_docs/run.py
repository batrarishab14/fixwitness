#!/usr/bin/env python3
"""PySpark old/new pairs written from the NULL-semantics rules on Spark's public docs page, run once, untuned.
    python benchmark/pyspark_docs/run.py     (needs pyspark and Java; writes results.csv and RESULTS.md)

Author of the cases: Claude (Sonnet 5.5), same author as the tool, written BEFORE the first run and not edited after.
Source of every rule: https://spark.apache.org/docs/latest/sql-ref-null-semantics.html (read through a page-fetch tool
that summarises the page; its examples and documented results are the only source of the rules). `expected` is what
the documented semantics say: DIFFERS (the edit changes results) or SAME (a pure refactor).
Each case is checked with the equivalence core's PySpark adapter, default settings: 3 generated inputs, row order ignored
unless `ordered`. Catch = a DIFFERS case reported FAIL. False alarm = a SAME case reported FAIL.
"""
import csv, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCHEMA = {"id": "str", "x": "int"}
NS = "https://spark.apache.org/docs/latest/sql-ref-null-semantics.html"
# (id, expected, rule on the page, old body, new body, ordered)
CASES = [
 ("D01", "DIFFERS", "comparison with NULL is NULL; WHERE drops it", 'df.filter(F.col("x") > 0)', 'df.filter((F.col("x") > 0) | F.col("x").isNull())', False),
 ("D02", "DIFFERS", "x != 1 drops NULL rows; <=> keeps them", 'df.filter(F.col("x") != 1)', 'df.filter(~F.col("x").eqNullSafe(1))', False),
 ("D03", "DIFFERS", "count(*) counts NULLs, count(col) skips them", 'df.agg(F.count(F.lit(1)).alias("n"))', 'df.agg(F.count("x").alias("n"))', False),
 ("D04", "DIFFERS", "max skips NULLs and is NULL on all-NULL input", 'df.groupBy("id").agg(F.max("x").alias("m"))', 'df.groupBy("id").agg(F.coalesce(F.max("x"), F.lit(0)).alias("m"))', False),
 ("D05", "DIFFERS", "default ORDER BY puts NULLs first", 'df.orderBy("x")', 'df.orderBy(F.col("x").asc_nulls_last())', True),
 ("D06", "DIFFERS", "NOT IN with a NULL in the list returns nothing", 'df.filter(~F.col("x").isin(1, 2))', 'df.filter(~F.col("x").isin(1, 2, None))', False),
 ("D07", "DIFFERS", "coalesce returns the first non-NULL", 'df.select("id", "x")', 'df.select("id", F.coalesce("x", F.lit(0)).alias("x"))', False),
 ("D08", "DIFFERS", "count(col) skips NULLs per group", 'df.groupBy("id").agg(F.count("x").alias("n"))', 'df.groupBy("id").count()', False),
 ("D09", "DIFFERS", "NULL <=> 5 is false, = is NULL", 'df.filter(F.col("x") == 5)', 'df.filter(F.col("x").eqNullSafe(5) | F.col("x").isNull())', False),
 ("S01", "SAME", "filter and where are the same", 'df.filter(F.col("x") > 0)', 'df.where(F.col("x") > 0)', False),
 ("S02", "SAME", "WHERE drops NULL-condition rows, so isNotNull is redundant", 'df.filter(F.col("x") > 0)', 'df.filter((F.col("x") > 0) & F.col("x").isNotNull())', False),
 ("S03", "SAME", "<=> is eqNullSafe", 'df.filter(F.col("x").eqNullSafe(1))', 'df.filter(F.expr("x <=> 1"))', False),
 ("S04", "SAME", "filter order does not change the result", 'df.filter(F.col("x") > 0).filter(F.col("id") != "a")', 'df.filter(F.col("id") != "a").filter(F.col("x") > 0)', False),
 ("S05", "SAME", "count(*) equals count(1)", 'df.groupBy("id").agg(F.count(F.lit(1)).alias("n"))', 'df.groupBy("id").count().withColumnRenamed("count", "n")', False),
 ("S06", "SAME", "max is max", 'df.groupBy("id").agg(F.max("x").alias("m"))', 'df.groupBy("id").agg(F.expr("max(x)").alias("m"))', False),
 ("S07", "SAME", "coalesce(x, NULL) is x", 'df.select("id", "x")', 'df.select("id", F.coalesce(F.col("x"), F.lit(None).cast("long")).alias("x"))', False),
 ("S08", "SAME", "UNION is null-safe and deduplicates; DISTINCT treats NULLs as one value", 'df.distinct()', 'df.union(df).distinct()', False),
 ("S09", "SAME", "isnull is isNull", 'df.filter(F.col("x").isNull())', 'df.filter(F.isnull("x"))', False),
 ("S10", "SAME", "default ORDER BY is NULLS FIRST", 'df.orderBy("x")', 'df.orderBy(F.col("x").asc_nulls_first())', True),
]


def main():
    from fixwitness.equiv import driver, pyspark_adapter as pa
    why = pa.available()
    if why:
        sys.exit(f"UNVERIFIED: {why}")
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for cid, exp, rule, old, new, ordered in CASES:
            paths = []
            for side, body in (("old", old), ("new", new)):
                p = Path(tmp) / f"{cid}_{side}.py"
                p.write_text(f"from pyspark.sql import functions as F\nSCHEMA = {SCHEMA!r}\ndef f(df):\n    return {body}\n")
                paths.append(f"{p}:f")
            r = driver.check(pa.PySparkAdapter(), paths[0], paths[1], SCHEMA, n=3, ordered=ordered)
            v = r["proof"]["verdict"].upper()
            rows.append((cid, exp, v, rule, old, new, ordered))
    import pyspark
    with open(HERE / "results.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["id", "expected", "verdict", "rule", "old", "new", "ordered", "pyspark", "source"])
        for r in rows:
            w.writerow([*r, pyspark.__version__, NS])
    d = [r for r in rows if r[1] == "DIFFERS"]; s = [r for r in rows if r[1] == "SAME"]
    caught = sum(r[2] == "FAIL" for r in d); fa = sum(r[2] == "FAIL" for r in s)
    L = ["# PySpark pairs from the Spark NULL-semantics page: results (one run, untuned)", "",
         f"`python benchmark/pyspark_docs/run.py`, pyspark {pyspark.__version__}, adapter defaults (3 generated inputs). "
         "Cases written by Claude (same author as the tool) before the run, from rules on " + NS + " (read through a summarising fetch tool). "
         "Small, same-author set: a smoke measurement, not evidence of general accuracy.", "",
         f"- changes that alter results caught: {caught}/{len(d)}", f"- pure refactors flagged (false alarms): {fa}/{len(s)}", "",
         "| Case | Expected | Verdict | Rule |", "|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} |")
    (HERE / "RESULTS.md").write_text("\n".join(L) + "\n")
    print(f"caught {caught}/{len(d)}; false alarms {fa}/{len(s)}")


if __name__ == "__main__":
    main()
