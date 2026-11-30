# rewrite: region looked up with a dict instead of a merge
import pandas as pd


def report(orders: pd.DataFrame, customers: pd.DataFrame) -> pd.DataFrame:
    lookup = dict(zip(customers["customer_id"], customers["region"]))  # last duplicate wins; duplicates are identical rows
    df = orders[orders["status"].str.lower() == "completed"].copy()
    df["region"] = df["customer_id"].map(lookup).fillna("unknown").str.lower()
    g = df.groupby("region")
    res = pd.DataFrame({
        "orders": g["order_id"].nunique(),
        "revenue": g["amount"].sum(),
        "avg_amount": g["amount"].mean().round(2),
    }).reset_index()
    return res
