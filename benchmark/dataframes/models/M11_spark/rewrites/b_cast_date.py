# rewrite: month from a date cast instead of to_date; filter applied before the derived column
from pyspark.sql import DataFrame, functions as F


def report(events: DataFrame) -> DataFrame:
    buys = (events.dropDuplicates(["event_id"])
            .where(F.col("kind") == "buy")
            .withColumn("month", F.date_format(F.col("event_date").cast("date"), "yyyy-MM")))
    out = buys.groupBy("month").agg(
        F.count("event_id").alias("purchases"),
        F.countDistinct("user_id").alias("buyers"),
        F.sum("value").alias("total_value"),
        F.sum(F.when(F.col("value") >= 50, 1).otherwise(0)).alias("big"),
    )
    return out.withColumn("avg_value", F.round(F.col("total_value") / F.col("purchases"), 2))
