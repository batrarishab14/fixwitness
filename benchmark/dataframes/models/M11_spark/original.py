# title: pyspark groupby report: per-month event counts and big-spend users, de-duplicated by event_id
from pyspark.sql import DataFrame, functions as F


def report(events: DataFrame) -> DataFrame:
    df = events.dropDuplicates(["event_id"])
    df = df.withColumn("month", F.date_format(F.to_date("event_date"), "yyyy-MM"))
    buys = df.filter(F.col("kind") == "buy")
    out = buys.groupBy("month").agg(
        F.count("event_id").alias("purchases"),
        F.countDistinct("user_id").alias("buyers"),
        F.sum("value").alias("total_value"),
        F.sum(F.when(F.col("value") >= 50, 1).otherwise(0)).alias("big"),
    )
    return out.withColumn("avg_value", F.round(F.col("total_value") / F.col("purchases"), 2))
