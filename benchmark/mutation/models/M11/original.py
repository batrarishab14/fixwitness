# title: pandas groupby report: per-month event counts and big-spend users, de-duplicated by event_id
import pandas as pd


def report(events: pd.DataFrame) -> pd.DataFrame:
    df = events.drop_duplicates("event_id").copy()
    df["month"] = pd.to_datetime(df["event_date"]).dt.to_period("M").astype(str)
    buys = df[df["kind"] == "buy"]
    out = buys.groupby("month", as_index=False).agg(
        purchases=("event_id", "size"),
        buyers=("user_id", "nunique"),
        total_value=("value", "sum"),
        big=("value", lambda s: int((s >= 50).sum())),
    )
    out["avg_value"] = (out["total_value"] / out["purchases"]).round(2)
    return out
