# rewrite: chained, boolean mask named, agg via named aggregation with a helper
import pandas as pd


def _big(s):
    return int((s >= 50).sum())


def report(events: pd.DataFrame) -> pd.DataFrame:
    uniq = events.drop_duplicates(subset="event_id")
    mask = uniq["kind"].eq("buy")
    res = (
        uniq[mask]
        .assign(month=lambda d: pd.to_datetime(d["event_date"]).dt.strftime("%Y-%m"))
        .groupby("month", as_index=False)
        .agg(purchases=("event_id", "size"), buyers=("user_id", "nunique"),
             total_value=("value", "sum"), big=("value", _big))
    )
    res["avg_value"] = (res["total_value"] / res["purchases"]).round(2)
    return res
