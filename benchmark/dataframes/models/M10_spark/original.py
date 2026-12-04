# title: pyspark groupby report: completed revenue per region
from pyspark.sql import DataFrame, functions as F


def report(orders: DataFrame, customers: DataFrame) -> DataFrame:
    done = orders.filter(F.lower(F.col("status")) == "completed")
    people = customers.dropDuplicates(["customer_id"])
    merged = done.join(people, on="customer_id", how="left")
    merged = merged.withColumn("region", F.lower(F.coalesce(F.col("region"), F.lit("unknown"))))
    return merged.groupBy("region").agg(
        F.countDistinct("order_id").alias("orders"),
        F.sum("amount").alias("revenue"),
        F.round(F.avg("amount"), 2).alias("avg_amount"),
    )
