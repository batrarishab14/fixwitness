# title: pandas groupby report: completed revenue per region
import pandas as pd


def report(orders: pd.DataFrame, customers: pd.DataFrame) -> pd.DataFrame:
    done = orders[orders["status"].str.lower() == "completed"]
    people = customers.drop_duplicates("customer_id")
    merged = done.merge(people, on="customer_id", how="left")
    merged["region"] = merged["region"].fillna("unknown").str.lower()
    out = merged.groupby("region", as_index=False).agg(
        orders=("order_id", "nunique"),
        revenue=("amount", "sum"),
        avg_amount=("amount", "mean"),
    )
    out["avg_amount"] = out["avg_amount"].round(2)
    return out
