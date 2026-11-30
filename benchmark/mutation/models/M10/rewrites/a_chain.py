# rewrite: method chain, assign instead of mutation, renamed variables
import pandas as pd


def report(orders: pd.DataFrame, customers: pd.DataFrame) -> pd.DataFrame:
    return (
        orders.loc[orders["status"].str.lower().eq("completed")]
        .merge(customers.drop_duplicates(subset=["customer_id"]), how="left", on="customer_id")
        .assign(region=lambda d: d["region"].fillna("unknown").str.lower())
        .groupby("region", as_index=False)
        .agg(orders=("order_id", "nunique"), revenue=("amount", "sum"), avg_amount=("amount", "mean"))
        .assign(avg_amount=lambda d: d["avg_amount"].round(2))
    )
