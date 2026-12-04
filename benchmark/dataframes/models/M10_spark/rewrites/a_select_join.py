# rewrite: customers projected first, region filled with when/isNull, same aggregates
from pyspark.sql import DataFrame, functions as F


def report(orders: DataFrame, customers: DataFrame) -> DataFrame:
    people = customers.select("customer_id", "region").dropDuplicates(["customer_id"])
    joined = (orders.where(F.lower("status") == "completed")
              .join(people, "customer_id", "left")
              .withColumn("region", F.when(F.col("region").isNull(), F.lit("unknown")).otherwise(F.col("region")))
              .withColumn("region", F.lower("region")))
    out = (joined.groupBy("region")
           .agg(F.countDistinct("order_id").alias("orders"),
                F.sum("amount").alias("revenue"),
                F.avg("amount").alias("avg_amount")))
    return out.withColumn("avg_amount", F.round("avg_amount", 2))
