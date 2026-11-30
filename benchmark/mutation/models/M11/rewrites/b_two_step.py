# rewrite: counts and sums computed separately and joined
import pandas as pd


def report(events: pd.DataFrame) -> pd.DataFrame:
    df = events.drop_duplicates("event_id")
    df = df.loc[df["kind"] == "buy"].copy()
    df["month"] = pd.to_datetime(df["event_date"]).dt.strftime("%Y-%m")
    g = df.groupby("month")
    out = pd.concat([
        g.size().rename("purchases"),
        g["user_id"].nunique().rename("buyers"),
        g["value"].sum().rename("total_value"),
        df.assign(b=df["value"] >= 50).groupby("month")["b"].sum().astype(int).rename("big"),
    ], axis=1).reset_index()
    out["avg_value"] = (out["total_value"] / out["purchases"]).round(2)
    return out
